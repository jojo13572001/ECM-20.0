#!/usr/bin/env python3
"""ECM CTC style BD-rate benchmark for Windows (also runs on Linux/macOS).

Runs the anchor and the test EncoderApp/DecoderApp on every selected sequence x QP x
configuration, in parallel, then parses bitrate, Y/U/V PSNR, encoding and decoding time
from the logs and computes BD-rate per sequence, per class and overall.

Only the Python 3.8+ standard library is needed.

Sub-commands
  list    show which YUV files are needed and whether they are found in seq_dir
  run     encode (and decode) everything selected; finished jobs are skipped, so it can resume
  report  parse logs and write results/BD-rate tables
  all     run, then report

Examples (PowerShell)
  python ecm_bench.py list   --config bench.json
  python ecm_bench.py run    --config bench.json --cfgs RA --classes C,D --frames 33 --jobs 4 --tag quick
  python ecm_bench.py report --config bench.json --tag quick
  python ecm_bench.py all    --config bench.json --cfgs AI,RA,LB --jobs 6

See README.md for details.
"""
import argparse
import concurrent.futures as cf
import csv
import datetime
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bdrate import bd_rate  # noqa: E402

# ----------------------------------------------------------------------------------------
# CTC description.  Taken from ECM-20.0 cfg/per-sequence and cfg/per-class.  The class /
# configuration matrix and overall-average sets follow the JVET CTC convention; check them
# against the CTC document you report against (see ECM20_CTC_sequences.md).
# ----------------------------------------------------------------------------------------
SEQUENCES = [
    # (class, name, per-sequence cfg file)
    ("A1", "Tango2", "Tango2.cfg"),
    ("A1", "FoodMarket4", "FoodMarket4.cfg"),
    ("A1", "Campfire", "Campfire.cfg"),
    ("A2", "CatRobot", "CatRobot.cfg"),
    ("A2", "DaylightRoad2", "DaylightRoad2.cfg"),
    ("A2", "ParkRunning3", "ParkRunning3.cfg"),
    ("B", "MarketPlace", "MarketPlace.cfg"),
    ("B", "RitualDance", "RitualDance.cfg"),
    ("B", "Cactus", "Cactus.cfg"),
    ("B", "BasketballDrive", "BasketballDrive.cfg"),
    ("B", "BQTerrace", "BQTerrace.cfg"),
    ("C", "BasketballDrill", "BasketballDrill.cfg"),
    ("C", "BQMall", "BQMall.cfg"),
    ("C", "PartyScene", "PartyScene.cfg"),
    ("C", "RaceHorsesC", "RaceHorsesC.cfg"),
    ("D", "BasketballPass", "BasketballPass.cfg"),
    ("D", "BQSquare", "BQSquare.cfg"),
    ("D", "BlowingBubbles", "BlowingBubbles.cfg"),
    ("D", "RaceHorses", "RaceHorses.cfg"),
    ("E", "FourPeople", "FourPeople.cfg"),
    ("E", "Johnny", "Johnny.cfg"),
    ("E", "KristenAndSara", "KristenAndSara.cfg"),
    ("F", "ArenaOfValor", "ArenaOfValor.cfg"),
    ("F", "BasketballDrillText", "BasketballDrillText.cfg"),
    ("F", "SlideEditing", "SlideEditing.cfg"),
    ("F", "SlideShow", "SlideShow.cfg"),
    ("TGM", "FlyingGraphics", "FlyingGraphics_420.cfg"),
    ("TGM", "Desktop", "Desktop_420.cfg"),
    ("TGM", "Console", "Console_420.cfg"),
    ("TGM", "ChineseEditing", "ChineseEditing_420.cfg"),
]

CONFIGS = {
    # name: (main cfg file, classes run by default, classes in "Overall", optional classes)
    "AI": ("encoder_intra_ecm.cfg", ["A1", "A2", "B", "C", "D", "E"], ["A1", "A2", "B", "C", "E"], ["F", "TGM"]),
    "RA": ("encoder_randomaccess_ecm.cfg", ["A1", "A2", "B", "C", "D"], ["A1", "A2", "B", "C"], ["F", "TGM"]),
    "LB": ("encoder_lowdelay_ecm.cfg", ["B", "C", "D", "E"], ["B", "C", "E"], ["F", "TGM"]),
    "LP": ("encoder_lowdelay_P_ecm.cfg", ["B", "C", "D", "E"], ["B", "C", "E"], ["F", "TGM"]),
}

# cfg/per-class files of ECM-20.0, mapped by file name (override with "per_class" in bench.json)
PER_CLASS = {
    "AI": {"A1": "classA.cfg", "A2": "classA.cfg", "F": "classF.cfg", "TGM": "classF.cfg"},
    "RA": {"A1": "classA_randomaccess.cfg", "A2": "classA_randomaccess.cfg", "B": "classB_randomaccess.cfg",
           "C": "classC_randomaccess.cfg", "D": "classD_randomaccess.cfg", "F": "classF.cfg", "TGM": "classF.cfg"},
    "LB": {"B": "classB_lowdelay.cfg", "F": "classF_lowdelay.cfg", "TGM": "classF_lowdelay.cfg"},
    "LP": {"B": "classB_lowdelay.cfg", "F": "classF_lowdelay.cfg", "TGM": "classF_lowdelay.cfg"},
}

DEFAULT_QPS = [22, 27, 32, 37]

# Parallel "weight" per class: a job of weight w takes w of the --slots.  4K ECM encodes
# need many GB of RAM; keep total weight below what the machine can hold.
DEFAULT_WEIGHT = {"A1": 4, "A2": 4, "B": 2, "F": 1, "TGM": 2, "C": 1, "D": 1, "E": 1}

CLASS_ORDER = ["A1", "A2", "B", "C", "D", "E", "F", "TGM"]


# ----------------------------------------------------------------------------------------
def read_cfg(path):
    vals = {}
    with open(path, encoding="utf-8", errors="replace") as fp:
        for line in fp:
            line = line.split("#", 1)[0].strip()
            if ":" in line:
                k, v = line.split(":", 1)
                vals[k.strip()] = v.strip()
    return vals


def load_config(path):
    with open(path, encoding="utf-8") as fp:
        cfg = json.load(fp)
    for side in ("anchor", "test"):
        if side not in cfg:
            sys.exit("bench.json needs an '%s' section" % side)
        for key in ("enc", "cfg_root"):
            if key not in cfg[side]:
                sys.exit("bench.json: %s.%s is missing" % (side, key))
    cfg.setdefault("qps", DEFAULT_QPS)
    cfg.setdefault("out_dir", "ecm_bench_out")
    cfg.setdefault("seq_dir", ".")
    cfg.setdefault("decode", True)
    cfg.setdefault("slots", 4)
    cfg.setdefault("low_priority", True)
    cfg.setdefault("weights", {})
    cfg.setdefault("per_class", {})
    cfg.setdefault("intra_period", {})
    return cfg


def seq_cfg_path(conf, side, seqcfg):
    s = conf[side]
    return os.path.join(s["cfg_root"], s.get("per_sequence_dir", "per-sequence"), seqcfg)


def intra_period_for(cfgname, fps, conf):
    """RA intra period: about one second, a multiple of the ECM RA GOP size 32."""
    if cfgname != "RA":
        return None
    table = conf.get("intra_period") or {}
    key = str(int(round(float(fps))))
    if key in table:
        return int(table[key])
    return 32 if float(fps) <= 32 else 64


class YuvIndex:
    def __init__(self, roots):
        self.roots = [roots] if isinstance(roots, str) else list(roots)
        self._index = None

    def find(self, filename):
        for r in self.roots:
            p = os.path.join(r, filename)
            if os.path.isfile(p):
                return p
        if self._index is None:
            self._index = {}
            for r in self.roots:
                for dp, _, files in os.walk(r):
                    for f in files:
                        self._index.setdefault(f.lower(), os.path.join(dp, f))
        return self._index.get(filename.lower())


def selected(args, conf):
    cfgs = [c.strip().upper() for c in args.cfgs.split(",")] if args.cfgs else ["AI", "RA", "LB"]
    want_cls = [c.strip().upper() for c in args.classes.split(",")] if args.classes else None
    want_seq = [s.strip().lower() for s in args.seqs.split(",")] if args.seqs else None
    qps = [int(q) for q in args.qps.split(",")] if args.qps else [int(q) for q in conf["qps"]]
    out = []
    for c in cfgs:
        if c not in CONFIGS:
            sys.exit("unknown configuration %s (use AI, RA, LB, LP)" % c)
        main, default_cls, _, optional = CONFIGS[c]
        for cls, name, seqcfg in SEQUENCES:
            if want_seq is not None:
                if name.lower() not in want_seq:
                    continue
                if cls not in default_cls + optional:
                    continue
            elif want_cls is not None:
                if cls not in want_cls or cls not in default_cls + optional:
                    continue
            elif cls not in default_cls and not (args.optional and cls in optional):
                continue
            out.append((c, cls, name, seqcfg))
    return out, qps


# ----------------------------------------------------------------------------------------
class WeightedSlots:
    def __init__(self, total):
        self.total = total
        self.used = 0
        self.cv = threading.Condition()

    def acquire(self, w):
        w = min(w, self.total)
        with self.cv:
            while self.used + w > self.total:
                self.cv.wait()
            self.used += w
        return w

    def release(self, w):
        with self.cv:
            self.used -= w
            self.cv.notify_all()


SUMMARY_RE = re.compile(r"SUMMARY\s*-+")
TIME_ENC_RE = re.compile(r"Total Time\)?:\s*([0-9.]+)(?:\s*\(\s*([0-9.]+)\s*\))?\s*sec\.\s*\[user\]\s*([0-9.]+)(?:\s*\(\s*([0-9.]+)\s*\))?\s*sec\.\s*\[elapsed\]")
TIME_DEC_RE = re.compile(r"Total Time:\s*([0-9.]+)\s*sec")


def parse_enc_log(path):
    """Return dict with frames, kbps, Y, U, V, YUV, enc_user, enc_elapsed or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fp:
            text = fp.read()
    except OSError:
        return None
    m = SUMMARY_RE.search(text)
    if not m:
        return None
    lines = text[m.end():].splitlines()
    res = None
    for i, line in enumerate(lines):
        if "Total Frames" in line and "Bitrate" in line:
            head = line.split("|", 1)[1].split()
            for nxt in lines[i + 1:i + 4]:
                tok = nxt.split()
                if len(tok) >= 3 and tok[0].isdigit():
                    vals = tok[2:]
                    res = {"frames": int(tok[0])}
                    for h, v in zip(head, vals):
                        try:
                            res[h] = float(v)
                        except ValueError:
                            pass
                    break
            break
    if not res or "Bitrate" not in res:
        return None
    out = {
        "frames": res["frames"],
        "kbps": res["Bitrate"],
        "Y": res.get("Y-PSNR", res.get("Y-WPSNR")),
        "U": res.get("U-PSNR", res.get("U-WPSNR")),
        "V": res.get("V-PSNR", res.get("V-WPSNR")),
        "YUV": res.get("YUV-PSNR", res.get("YUV-WPSNR")),
    }
    t = TIME_ENC_RE.search(text)
    if t:
        # with HDR metrics built in, the first number excludes metric time and the one in brackets includes it
        out["enc_user"] = float(t.group(1))
        out["enc_elapsed"] = float(t.group(3))
    return out


def parse_dec_log(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fp:
            text = fp.read()
    except OSError:
        return None
    t = TIME_DEC_RE.findall(text)
    return float(t[-1]) if t else None


def md5sum(path):
    h = hashlib.md5()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def job_dir(conf, tag, side, cfgname, name, qp):
    return os.path.join(conf["out_dir"], tag, side, cfgname, name, "QP%d" % qp)


def build_enc_cmd(conf, side, cfgname, cls, seqcfg, yuv, qp, frames, bin_path, rec_path):
    s = conf[side]
    root = s["cfg_root"]
    main = os.path.join(root, CONFIGS[cfgname][0])
    cmd = [s["enc"], "-c", main]
    per_class = dict(PER_CLASS.get(cfgname, {}))
    per_class.update(conf["per_class"].get(cfgname, {}))
    pc = per_class.get(cls)
    if pc:
        cmd += ["-c", os.path.join(root, "per-class", pc)]
    seq_path = seq_cfg_path(conf, side, seqcfg)
    cmd += ["-c", seq_path, "-i", yuv, "-b", bin_path, "-q", str(qp)]
    seqv = read_cfg(seq_path)
    ip = intra_period_for(cfgname, seqv.get("FrameRate", "30"), conf)
    if ip:
        cmd += ["--IntraPeriod=%d" % ip]
    if frames:
        cmd += ["-f", str(frames)]
    if rec_path:
        cmd += ["-o", rec_path]
    cmd += [str(a) for a in s.get("extra_args", [])]
    cmd += [str(a) for a in s.get("extra_args_" + cfgname, [])]
    return cmd


def run_job(conf, slots, job, args):
    side, cfgname, cls, name, seqcfg, qp, yuv = job
    d = job_dir(conf, args.tag, side, cfgname, name, qp)
    os.makedirs(d, exist_ok=True)
    enc_log = os.path.join(d, "enc.log")
    dec_log = os.path.join(d, "dec.log")
    bin_path = os.path.join(d, "str.bin")
    label = "%s %s %s QP%d" % (side, cfgname, name, qp)
    need_dec = conf["decode"] and not args.no_decode
    enc_done = parse_enc_log(enc_log) is not None
    dec_done = (not need_dec) or parse_dec_log(dec_log) is not None
    if enc_done and dec_done and not args.force:
        return label, "skip", 0.0
    if args.dry_run:
        rec = os.path.join(d, "rec.yuv") if args.verify else None
        print("[dry] " + subprocess.list2cmdline(build_enc_cmd(conf, side, cfgname, cls, seqcfg, yuv, qp, args.frames, bin_path, rec)))
        return label, "dry", 0.0
    weight = int(conf["weights"].get(cls, DEFAULT_WEIGHT.get(cls, 1)))
    w = slots.acquire(weight)
    t0 = time.time()
    try:
        flags = 0
        if os.name == "nt" and conf["low_priority"]:
            flags = 0x00004000  # BELOW_NORMAL_PRIORITY_CLASS
        rec = os.path.join(d, "rec.yuv") if args.verify else None
        if not enc_done or args.force:
            cmd = build_enc_cmd(conf, side, cfgname, cls, seqcfg, yuv, qp, args.frames, bin_path, rec)
            with open(enc_log, "w", encoding="utf-8") as lf:
                lf.write("# " + subprocess.list2cmdline(cmd) + "\n")
                lf.flush()
                p = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, creationflags=flags)
            if p.returncode != 0 or parse_enc_log(enc_log) is None:
                return label, "ENCODE FAILED (exit %d), see %s" % (p.returncode, enc_log), time.time() - t0
        if need_dec:
            dec = conf[side].get("dec")
            if not dec:
                return label, "no decoder set for %s" % side, time.time() - t0
            out = os.path.join(d, "dec.yuv") if args.verify else None
            cmd = [dec, "-b", bin_path] + (["-o", out] if out else [])
            with open(dec_log, "w", encoding="utf-8") as lf:
                lf.write("# " + subprocess.list2cmdline(cmd) + "\n")
                lf.flush()
                p = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, creationflags=flags)
            if p.returncode != 0 or parse_dec_log(dec_log) is None:
                return label, "DECODE FAILED (exit %d), see %s" % (p.returncode, dec_log), time.time() - t0
            if args.verify:
                ok = os.path.isfile(rec) and os.path.isfile(out) and md5sum(rec) == md5sum(out)
                with open(os.path.join(d, "verify.txt"), "w") as vf:
                    vf.write("match\n" if ok else "MISMATCH\n")
                for f in (rec, out):
                    if os.path.isfile(f):
                        os.remove(f)
                if not ok:
                    return label, "MISMATCH between encoder and decoder output", time.time() - t0
        return label, "ok", time.time() - t0
    finally:
        slots.release(w)


def cmd_list(conf, args):
    jobs, _ = selected(args, conf)
    idx = YuvIndex(conf["seq_dir"])
    seen = {}
    for cfgname, cls, name, seqcfg in jobs:
        seen.setdefault((cls, name, seqcfg), []).append(cfgname)
    total = 0.0
    missing = 0
    print("%-4s %-20s %-58s %9s  %-10s %s" % ("cls", "sequence", "input file", "GB", "configs", "found"))
    for (cls, name, seqcfg), cfgs in sorted(seen.items(), key=lambda kv: (CLASS_ORDER.index(kv[0][0]), kv[0][1])):
        sc = read_cfg(seq_cfg_path(conf, "anchor", seqcfg))
        w, h = int(sc["SourceWidth"]), int(sc["SourceHeight"])
        bd = int(sc.get("InputBitDepth", 8))
        n = int(sc.get("FramesToBeEncoded", 0))
        gb = w * h * 1.5 * (2 if bd > 8 else 1) * n / 1e9
        total += gb
        p = idx.find(sc["InputFile"])
        if not p:
            missing += 1
        print("%-4s %-20s %-58s %9.2f  %-10s %s" % (cls, name, sc["InputFile"], gb, ",".join(cfgs), p or "MISSING"))
    print("\n%d sequences, %.1f GB in total, %d missing" % (len(seen), total, missing))


def cmd_run(conf, args):
    sel, qps = selected(args, conf)
    sides = [s.strip() for s in args.sides.split(",")]
    idx = YuvIndex(conf["seq_dir"])
    jobs = []
    for cfgname, cls, name, seqcfg in sel:
        sc = read_cfg(seq_cfg_path(conf, "anchor", seqcfg))
        yuv = idx.find(sc["InputFile"])
        if not yuv:
            print("skip %s: %s not found under %s" % (name, sc["InputFile"], conf["seq_dir"]))
            continue
        for qp in qps:
            for side in sides:
                jobs.append((side, cfgname, cls, name, seqcfg, qp, yuv))
    # big jobs first so the slow 4K encodes do not end up last
    jobs.sort(key=lambda j: -int(conf["weights"].get(j[2], DEFAULT_WEIGHT.get(j[2], 1))))
    print("%d jobs, %d slots, tag '%s'%s" % (len(jobs), conf["slots"], args.tag,
                                             (", %d frames" % args.frames) if args.frames else ", full length"))
    slots = WeightedSlots(int(args.slots or conf["slots"]))
    workers = max(1, int(args.slots or conf["slots"]))
    failed = 0
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(run_job, conf, slots, j, args) for j in jobs]
        for n, f in enumerate(cf.as_completed(futs), 1):
            label, status, secs = f.result()
            if status not in ("ok", "skip", "dry"):
                failed += 1
            if status != "dry":
                print("[%d/%d %s] %-40s %s (%.0f s)" % (n, len(jobs), datetime.timedelta(seconds=int(time.time() - t0)),
                                                       label, status, secs), flush=True)
    print("done, %d failed" % failed)
    return failed


# ----------------------------------------------------------------------------------------
def geomean(v):
    v = [x for x in v if x and x > 0]
    return math.exp(sum(math.log(x) for x in v) / len(v)) if v else None


def collect(conf, args):
    sel, qps = selected(args, conf)
    rows = []
    for cfgname, cls, name, seqcfg in sel:
        for side in ("anchor", "test"):
            for qp in qps:
                d = job_dir(conf, args.tag, side, cfgname, name, qp)
                r = parse_enc_log(os.path.join(d, "enc.log"))
                if not r:
                    continue
                dt = parse_dec_log(os.path.join(d, "dec.log"))
                enc_t = r.get("enc_user") if args.time == "user" else r.get("enc_elapsed")
                rows.append(dict(side=side, cfg=cfgname, cls=cls, seq=name, qp=qp, frames=r["frames"], kbps=r["kbps"],
                                 Y=r["Y"], U=r["U"], V=r["V"], YUV=r["YUV"], enc_s=enc_t, dec_s=dt))
    return rows, sel, qps


def fmt(v, nd=2, pct=True):
    if v is None:
        return ""
    return ("%." + str(nd) + "f%%") % v if pct else ("%." + str(nd) + "f") % v


def cmd_report(conf, args):
    rows, sel, qps = collect(conf, args)
    rep = os.path.join(conf["out_dir"], args.tag, "report")
    os.makedirs(rep, exist_ok=True)
    keys = ["side", "cfg", "cls", "seq", "qp", "frames", "kbps", "Y", "U", "V", "YUV", "enc_s", "dec_s"]
    with open(os.path.join(rep, "results_raw.csv"), "w", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    data = {}
    for r in rows:
        data.setdefault((r["cfg"], r["seq"], r["side"]), {})[r["qp"]] = r

    md = ["# BD-rate report (%s)" % args.tag, "",
          "Test vs anchor, BD-rate by %s interpolation over QP %s. Negative = bit saving. "
          "EncT/DecT = test time / anchor time (sum over the QPs per sequence, geometric mean per class)."
          % (args.method, "/".join(map(str, qps))), ""]
    summary_csv = []
    for cfgname in [c for c in ["AI", "RA", "LB", "LP"] if any(s[0] == c for s in sel)]:
        per_seq = []
        for c2, cls, name, _ in sel:
            if c2 != cfgname:
                continue
            a = data.get((cfgname, name, "anchor"), {})
            t = data.get((cfgname, name, "test"), {})
            ok = all(q in a for q in qps) and all(q in t for q in qps)
            res = dict(cls=cls, seq=name, complete=ok)
            if ok:
                for comp in ("Y", "U", "V"):
                    try:
                        res[comp] = bd_rate([a[q]["kbps"] for q in qps], [a[q][comp] for q in qps],
                                            [t[q]["kbps"] for q in qps], [t[q][comp] for q in qps], args.method)
                    except ValueError as e:
                        res[comp] = None
                        res["note"] = str(e)
                for key, out in (("enc_s", "EncT"), ("dec_s", "DecT")):
                    sa = [a[q][key] for q in qps]
                    st = [t[q][key] for q in qps]
                    res[out] = (sum(st) / sum(sa)) if all(sa) and all(st) and sum(sa) > 0 else None
            per_seq.append(res)
        md += ["## %s" % cfgname, "", "| Class | Sequence | Y | U | V | EncT | DecT |", "|---|---|---:|---:|---:|---:|---:|"]
        for r in per_seq:
            if not r["complete"]:
                md.append("| %s | %s | (incomplete) | | | | |" % (r["cls"], r["seq"]))
            else:
                md.append("| %s | %s | %s | %s | %s | %s | %s |" % (r["cls"], r["seq"], fmt(r.get("Y")), fmt(r.get("U")), fmt(r.get("V")),
                                                                    fmt(r["EncT"] and r["EncT"] * 100, 0), fmt(r["DecT"] and r["DecT"] * 100, 0)))
            summary_csv.append(dict(cfg=cfgname, cls=r["cls"], seq=r["seq"], Y=r.get("Y"), U=r.get("U"), V=r.get("V"),
                                    EncT=r.get("EncT"), DecT=r.get("DecT"), complete=r["complete"]))
        md += ["", "| Class | n | Y | U | V | EncT | DecT |", "|---|---:|---:|---:|---:|---:|---:|"]
        groups = [(c, [c]) for c in CLASS_ORDER]
        groups.append(("Overall (%s)" % ",".join(CONFIGS[cfgname][2]), CONFIGS[cfgname][2]))
        for gname, members in groups:
            rs = [r for r in per_seq if r["cls"] in members]
            if not rs:
                continue
            done = [r for r in rs if r["complete"] and r.get("Y") is not None]
            if gname.startswith("Overall") and len(done) < len(rs):
                md.append("| %s | %d/%d | (incomplete) | | | | |" % (gname, len(done), len(rs)))
                continue
            if not done:
                continue
            avg = lambda k: sum(r[k] for r in done if r.get(k) is not None) / max(1, len([r for r in done if r.get(k) is not None]))
            enc = geomean([r["EncT"] for r in done])
            dec = geomean([r["DecT"] for r in done])
            md.append("| %s | %d/%d | %s | %s | %s | %s | %s |" % (gname, len(done), len(rs), fmt(avg("Y")), fmt(avg("U")), fmt(avg("V")),
                                                                   fmt(enc and enc * 100, 0), fmt(dec and dec * 100, 0)))
            summary_csv.append(dict(cfg=cfgname, cls=gname, seq="", Y=avg("Y"), U=avg("U"), V=avg("V"), EncT=enc, DecT=dec,
                                    complete=len(done) == len(rs)))
        md.append("")
        # paste-ready rows for the JVET template: one row per sequence and QP, columns kbps Y U V EncT DecT
        for side in ("anchor", "test"):
            with open(os.path.join(rep, "paste_%s_%s.tsv" % (cfgname, side)), "w", newline="") as fp:
                fp.write("# class\tsequence\tQP\tkbps\tY-PSNR\tU-PSNR\tV-PSNR\tEncT[s]\tDecT[s]\n")
                for c2, cls, name, _ in sel:
                    if c2 != cfgname:
                        continue
                    for q in qps:
                        r = data.get((cfgname, name, side), {}).get(q)
                        if r:
                            fp.write("%s\t%s\t%d\t%.4f\t%.4f\t%.4f\t%.4f\t%s\t%s\n" % (cls, name, q, r["kbps"], r["Y"], r["U"], r["V"],
                                                                                    "" if r["enc_s"] is None else "%.1f" % r["enc_s"],
                                                                                    "" if r["dec_s"] is None else "%.1f" % r["dec_s"]))
                        else:
                            fp.write("%s\t%s\t%d\t\t\t\t\t\t\n" % (cls, name, q))
    with open(os.path.join(rep, "bdrate_summary.csv"), "w", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=["cfg", "cls", "seq", "Y", "U", "V", "EncT", "DecT", "complete"])
        w.writeheader()
        w.writerows(summary_csv)
    with open(os.path.join(rep, "summary.md"), "w", encoding="utf-8") as fp:
        fp.write("\n".join(md) + "\n")
    print("\n".join(md))
    print("\nwritten to %s" % rep)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["list", "run", "report", "all"])
    ap.add_argument("--config", default="bench.json")
    ap.add_argument("--cfgs", help="AI,RA,LB,LP (default AI,RA,LB)")
    ap.add_argument("--classes", help="e.g. B,C  (default: the CTC classes of each configuration)")
    ap.add_argument("--seqs", help="sequence names, e.g. BQMall,Cactus")
    ap.add_argument("--optional", action="store_true", help="also run the optional classes F and TGM")
    ap.add_argument("--qps", help="override QPs, e.g. 22,27,32,37")
    ap.add_argument("--frames", type=int, help="encode only this many input frames (quick check; not CTC)")
    ap.add_argument("--slots", type=int, help="parallel capacity (overrides bench.json 'slots')")
    ap.add_argument("--sides", default="anchor,test", help="anchor,test or just one of them")
    ap.add_argument("--tag", default="ctc", help="name of this run; results go to out_dir/<tag>")
    ap.add_argument("--no-decode", action="store_true", help="skip decoding (no DecT)")
    ap.add_argument("--verify", action="store_true", help="write recon + decoded YUV, compare md5, delete them")
    ap.add_argument("--force", action="store_true", help="re-run jobs that already have results")
    ap.add_argument("--dry-run", action="store_true", help="print encoder commands only")
    ap.add_argument("--method", default="pchip", choices=["pchip", "poly"])
    ap.add_argument("--time", default="user", choices=["user", "elapsed"], help="which encoder time to report")
    args = ap.parse_args()
    if args.frames and args.tag == "ctc":
        args.tag = "quick%d" % args.frames
    conf = load_config(args.config)
    if args.command == "list":
        cmd_list(conf, args)
    elif args.command == "run":
        sys.exit(1 if cmd_run(conf, args) else 0)
    elif args.command == "report":
        cmd_report(conf, args)
    else:
        cmd_run(conf, args)
        cmd_report(conf, args)


if __name__ == "__main__":
    main()
