#!/usr/bin/env python3
"""ECM CTC style BD-rate benchmark for Windows (also runs on Linux/macOS).

Runs the anchor and one or more test EncoderApp/DecoderApp builds on every selected sequence x QP x
configuration, in parallel, then parses bitrate, Y/U/V PSNR, encoding and decoding time
from the logs and computes BD-rate per sequence, per class and overall.

Only the Python 3.8+ standard library is needed.

Sub-commands
  build   build every entry with "src" into bins/<name> (skipped when already built from the same code)
  bench   check + run + report in one go (what to run comes from "run" in bench.json)
  check   check executables, cfg and YUV files (run this first on a new machine)
  list    show which YUV files are needed and whether they are found in seq_dir
  run     encode (and decode) everything selected; finished jobs are skipped, so it can resume
  report  parse logs and write results/BD-rate tables
  all     run, then report

Examples (PowerShell)
  python ecm_bench.py list   --config bench.json
  python ecm_bench.py run    --config bench.json --cfgs RA --classes C,D --frames 33 --slots 4 --tag quick
  python ecm_bench.py report --config bench.json --tag quick
  python ecm_bench.py all    --config bench.json --cfgs AI,RA,LB --slots 6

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
import shutil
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


EXE = ".exe" if os.name == "nt" else ""


def _abs(base, p):
    return os.path.normpath(os.path.join(base, os.path.expandvars(os.path.expanduser(p))))


def _side_conf(cfg, name, s, base):
    """One build: either 'src' (an ECM source tree, built by the 'build' command into bins/<name>,
    with optional 'defines') or 'bin' (a folder with ready EncoderApp/DecoderApp) or 'enc'/'dec'.
    Relative paths are taken from the folder of bench.json, so the whole package can be moved."""
    s = dict(s)
    if "src" in s:
        s["src"] = _abs(base, s["src"])
        s.setdefault("bin", os.path.join(cfg["bins_dir"], name))
        s.setdefault("cfg_root", os.path.join(s["src"], "cfg"))
    s["defines"] = [str(d) for d in s.get("defines", [])]
    if "bin" in s:
        s["bin"] = _abs(base, s["bin"])
        s.setdefault("enc", os.path.join(s["bin"], "EncoderApp" + EXE))
        s.setdefault("dec", os.path.join(s["bin"], "DecoderApp" + EXE))
    if "cfg_root" not in s and "cfg_root" in cfg:
        s["cfg_root"] = cfg["cfg_root"]
    for key in ("enc", "cfg_root"):
        if key not in s:
            sys.exit("bench.json: %s needs 'src' or 'bin' (and a cfg_root)" % name)
    for key in ("enc", "dec", "cfg_root"):
        if s.get(key):
            s[key] = _abs(base, s[key])
    return s


def load_config(path):
    with open(path, encoding="utf-8") as fp:
        cfg = json.load(fp)
    base = os.path.dirname(os.path.abspath(path))
    cfg["_base"] = base
    cfg["bins_dir"] = _abs(base, cfg.get("bins_dir", "bins"))
    cfg["build_dir"] = _abs(base, cfg.get("build_dir", "build"))
    cfg.setdefault("run", {})
    if "anchor" not in cfg:
        sys.exit("bench.json needs an 'anchor' section")
    tests = cfg.get("tests")
    if tests is None:
        if "test" not in cfg:
            sys.exit("bench.json needs a 'tests' section (or a single 'test')")
        tests = {"test": cfg["test"]}
    if "anchor" in tests:
        sys.exit("bench.json: a test cannot be called 'anchor'")
    cfg["_sides"] = {"anchor": _side_conf(cfg, "anchor", cfg["anchor"], base)}
    for name, s in tests.items():
        cfg["_sides"][name] = _side_conf(cfg, name, s, base)
    cfg["_tests"] = list(tests)
    for key in ("seq_dir", "out_dir"):
        if key in cfg:
            v = cfg[key] if isinstance(cfg[key], list) else [cfg[key]]
            v = [_abs(base, x) for x in v]
            cfg[key] = v if isinstance(cfg[key], list) else v[0]
    cfg.setdefault("qps", DEFAULT_QPS)
    cfg.setdefault("out_dir", os.path.join(base, "results"))
    cfg.setdefault("seq_dir", base)
    cfg.setdefault("decode", True)
    cfg.setdefault("slots", 4)
    cfg.setdefault("low_priority", True)
    cfg.setdefault("weights", {})
    cfg.setdefault("per_class", {})
    cfg.setdefault("intra_period", {})
    return cfg


def seq_cfg_path(conf, side, seqcfg):
    s = conf["_sides"][side]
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
    # VTM prints the totals after a "SUMMARY ---" line; ECM-20 prints them under "LayerId 0" only
    m = SUMMARY_RE.search(text)
    if not m:
        m = re.search(r"^\s*LayerId\s+0\s*$", text, re.M)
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
    s = conf["_sides"][side]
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
        nice = []
        if conf["low_priority"]:
            if os.name == "nt":
                flags = 0x00004000  # BELOW_NORMAL_PRIORITY_CLASS
            elif shutil.which("nice"):
                nice = ["nice", "-n", "10"]
        rec = os.path.join(d, "rec.yuv") if args.verify else None
        if not enc_done or args.force:
            cmd = nice + build_enc_cmd(conf, side, cfgname, cls, seqcfg, yuv, qp, args.frames, bin_path, rec)
            with open(enc_log, "w", encoding="utf-8") as lf:
                lf.write("# " + subprocess.list2cmdline(cmd) + "\n")
                lf.flush()
                p = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, creationflags=flags)
            if p.returncode != 0 or parse_enc_log(enc_log) is None:
                return label, "ENCODE FAILED (exit %d), see %s" % (p.returncode, enc_log), time.time() - t0
        if need_dec:
            dec = conf["_sides"][side].get("dec")
            if not dec:
                return label, "no decoder set for %s" % side, time.time() - t0
            out = os.path.join(d, "dec.yuv") if args.verify else None
            cmd = nice + [dec, "-b", bin_path] + (["-o", out] if out else [])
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


# ----------------------------------------------------------------------------------------
def src_fingerprint(src):
    """Hash of the source code (line endings ignored), to tell whether bins/<name> is up to date."""
    h = hashlib.sha1()
    files = []
    for top in ("source", "cmake"):
        for dp, dns, fns in os.walk(os.path.join(src, top)):
            dns.sort()
            files += [os.path.join(dp, f) for f in fns]
    files.append(os.path.join(src, "CMakeLists.txt"))
    for f in sorted(files):
        if not os.path.isfile(f):
            continue
        h.update(os.path.relpath(f, src).replace("\\", "/").encode())
        with open(f, "rb") as fp:
            h.update(fp.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def find_cmake():
    p = shutil.which("cmake")
    if p or os.name != "nt":
        return p
    vswhere = os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                           "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if os.path.isfile(vswhere):
        r = subprocess.run([vswhere, "-latest", "-products", "*", "-find",
                            r"Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"],
                           stdout=subprocess.PIPE)
        lines = r.stdout.decode(errors="replace").split()
        if lines and os.path.isfile(lines[0]):
            return lines[0]
    return None


def exe_version(path):
    try:
        r = subprocess.run([path, "--help"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        for line in r.stdout.decode("utf-8", "replace").splitlines():
            if "ECM" in line or "VVCSoftware" in line:
                return line.strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def cmd_build(conf, args):
    """Build every side that has 'src' into bins/<name>; skip those already built from the same code."""
    names = side_list(conf, args)
    todo = [n for n in names if conf["_sides"][n].get("src")]
    for n in names:
        if n not in todo:
            print("[%s] uses ready-made executables in %s" % (n, conf["_sides"][n].get("bin") or conf["_sides"][n]["enc"]))
    cmake = None
    jobs = args.slots or os.cpu_count() or 4
    failed = 0
    for name in todo:
        s = conf["_sides"][name]
        src, out, defines = s["src"], s["bin"], s["defines"]
        if not os.path.isfile(os.path.join(src, "CMakeLists.txt")):
            print("[%s] FAILED: %s is not an ECM source folder (no CMakeLists.txt)" % (name, src))
            failed += 1
            continue
        fp = src_fingerprint(src)
        info_path = os.path.join(out, "BUILD_INFO.json")
        info = {}
        if os.path.isfile(info_path):
            with open(info_path, encoding="utf-8") as f:
                info = json.load(f)
        have = all(os.path.isfile(os.path.join(out, a + EXE)) for a in ("EncoderApp", "DecoderApp"))
        if have and info.get("fingerprint") == fp and info.get("defines") == defines and not args.force:
            print("[%s] up to date (same source and defines), skipped" % name)
            continue
        cmake = cmake or find_cmake()
        if not cmake:
            sys.exit("cmake not found. Windows: install Visual Studio (Desktop development with C++) or CMake; "
                     "Linux: sudo apt install build-essential cmake")
        bdir = os.path.join(conf["build_dir"], name)
        # MSVC: ECM builds with warnings as errors and C4723 (possible divide by 0) fires in EncReshape.cpp
        extra = [str(f) for f in conf.get("cxx_flags", ["/wd4723"] if os.name == "nt" else [])]
        flags = " ".join(["-D" + d for d in defines] + extra)
        stamp = os.path.join(bdir, "defines.txt")
        # a change of source folder, flags or compiler (CC/CXX) needs a fresh cmake configure
        want = "\n".join([src, flags, os.environ.get("CC", ""), os.environ.get("CXX", "")])
        if os.path.isdir(bdir) and (not os.path.isfile(stamp) or open(stamp, encoding="utf-8").read() != want):
            shutil.rmtree(bdir)  # defines or source folder changed: configure from scratch
        os.makedirs(bdir, exist_ok=True)
        log = os.path.join(conf["build_dir"], name + ".log")
        t0 = time.time()
        print("[%s] building %s  defines: %s" % (name, src, " ".join(defines) or "(none)"), flush=True)
        # ECM writes its executables into <src>/bin; remove old ones so this build's are the ones we copy
        for dp, _, fns in os.walk(os.path.join(src, "bin")):
            for f in fns:
                if f in ("EncoderApp" + EXE, "DecoderApp" + EXE):
                    os.remove(os.path.join(dp, f))
        gen = [str(a) for a in conf.get("cmake_args", ["-A", "x64"] if os.name == "nt" else [])]
        steps = [[cmake, "-S", src, "-B", bdir, "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_CXX_FLAGS_INIT=" + flags] + gen,
                 [cmake, "--build", bdir, "--config", "Release", "--target", "EncoderApp", "DecoderApp",
                  "--parallel", str(jobs)]]
        ok = True
        with open(log, "w", encoding="utf-8") as lf:
            for cmd in steps:
                lf.write("# " + subprocess.list2cmdline(cmd) + "\n")
                lf.flush()
                if subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT).returncode != 0:
                    ok = False
                    break
        with open(stamp, "w", encoding="utf-8") as f:
            f.write(want)
        found = {}
        for dp, _, fns in os.walk(os.path.join(src, "bin")):
            for a in ("EncoderApp", "DecoderApp"):
                if a + EXE in fns:
                    found[a] = os.path.join(dp, a + EXE)
        if not ok or len(found) < 2:
            failed += 1
            print("[%s] FAILED, see %s; last lines:" % (name, log))
            with open(log, encoding="utf-8", errors="replace") as lf:
                print("".join(lf.readlines()[-15:]))
            continue
        os.makedirs(out, exist_ok=True)
        for a, p in found.items():
            shutil.copy2(p, os.path.join(out, a + EXE))
        if os.name == "nt":
            # ship the VC++ runtime next to the exe, so a machine without vc_redist can run it
            sysdir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
            for dll in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
                if os.path.isfile(os.path.join(sysdir, dll)):
                    shutil.copy2(os.path.join(sysdir, dll), out)
        info = dict(fingerprint=fp, defines=defines, src=src, built=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                    version=exe_version(os.path.join(out, "EncoderApp" + EXE)))
        with open(info_path, "w", encoding="utf-8") as f:
            json.dump(info, f, indent=1)
        print("[%s] OK in %.0f s -> %s" % (name, time.time() - t0, out), flush=True)
    print("build: %d failed" % failed if failed else "build: all OK")
    return failed


def cmd_bench(conf, args):
    """check + run + report in one go."""
    if cmd_check(conf, args):
        print("\nFix the problems above first (bench stops here).")
        return 1
    print()
    failed = cmd_run(conf, args)
    print()
    cmd_report(conf, args)
    return 1 if failed else 0


def side_list(conf, args):
    if not args.sides:
        return list(conf["_sides"])
    sides = [s.strip() for s in args.sides.split(",") if s.strip()]
    for s in sides:
        if s not in conf["_sides"]:
            sys.exit("unknown side '%s' (bench.json has: %s)" % (s, ", ".join(conf["_sides"])))
    return sides


def cmd_check(conf, args):
    """Check executables, cfg files and YUV files before a long run."""
    bad = 0
    for name, s in conf["_sides"].items():
        for key in ("enc", "dec"):
            p = s.get(key)
            ok = bool(p) and os.path.isfile(p)
            bad += not ok
            print("%-8s %-4s %-6s %s" % (name, key, "OK" if ok else "MISSING", p))
        main = os.path.join(s["cfg_root"], CONFIGS["AI"][0])
        ok = os.path.isfile(main)
        bad += not ok
        print("%-8s %-4s %-6s %s" % (name, "cfg", "OK" if ok else "MISSING", s["cfg_root"]))
    for name, s in conf["_sides"].items():
        p = s.get("enc")
        if p and os.path.isfile(p):
            try:
                r = subprocess.run([p, "--help"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
                first = r.stdout.decode("utf-8", "replace").strip().splitlines()
                line = next((l for l in first if "ECM" in l or "Encoder" in l), first[0] if first else "")
                print("%-8s runs: %s" % (name, line.strip()[:100]))
            except Exception as e:  # noqa: BLE001
                bad += 1
                print("%-8s CANNOT RUN %s: %s" % (name, p, e))
                print("         (missing VC++ runtime? install vc_redist.x64.exe, or keep the DLLs next to the exe)")
    print("seq_dir: %s" % conf["seq_dir"])
    print("out_dir: %s" % conf["out_dir"])
    print("slots  : %s (logical CPUs here: %s)" % (args.slots or conf["slots"], os.cpu_count()))
    print()
    missing = cmd_list(conf, args)
    if missing:
        print("\n%d YUV file(s) MISSING: copy them under seq_dir, or change seq_dir in bench.json" % missing)
    bad += missing
    print("\n" + ("check OK" if not bad else "check found %d problem(s)" % bad))
    return bad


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
    return missing


def cmd_run(conf, args):
    sel, qps = selected(args, conf)
    sides = side_list(conf, args)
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
    print("%d jobs, %d slots, tag '%s'%s" % (len(jobs), int(args.slots or conf["slots"]), args.tag,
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
        for side in conf["_sides"]:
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

    cfg_used = [c for c in ["AI", "RA", "LB", "LP"] if any(s[0] == c for s in sel)]
    md = ["# BD-rate report (%s)" % args.tag, "",
          "Each test vs anchor, BD-rate by %s interpolation over QP %s. Negative = bit saving. "
          "EncT/DecT = test time / anchor time (sum over the QPs per sequence, geometric mean per class)."
          % (args.method, "/".join(map(str, qps))), ""]
    overview = ["## Overview", "", "| Test | Config | n | Y | U | V | EncT | DecT |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    summary_csv = []
    detail = []
    for test in conf["_tests"]:
        for cfgname in cfg_used:
            per_seq = []
            for c2, cls, name, _ in sel:
                if c2 != cfgname:
                    continue
                a = data.get((cfgname, name, "anchor"), {})
                t = data.get((cfgname, name, test), {})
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
            detail += ["## %s vs anchor, %s" % (test, cfgname), "",
                       "| Class | Sequence | Y | U | V | EncT | DecT |", "|---|---|---:|---:|---:|---:|---:|"]
            for r in per_seq:
                if not r["complete"]:
                    detail.append("| %s | %s | (incomplete) | | | | |" % (r["cls"], r["seq"]))
                else:
                    detail.append("| %s | %s | %s | %s | %s | %s | %s |" % (r["cls"], r["seq"], fmt(r.get("Y")), fmt(r.get("U")), fmt(r.get("V")),
                                                                            fmt(r["EncT"] and r["EncT"] * 100, 0), fmt(r["DecT"] and r["DecT"] * 100, 0)))
                summary_csv.append(dict(test=test, cfg=cfgname, cls=r["cls"], seq=r["seq"], Y=r.get("Y"), U=r.get("U"), V=r.get("V"),
                                        EncT=r.get("EncT"), DecT=r.get("DecT"), complete=r["complete"]))
            detail += ["", "| Class | n | Y | U | V | EncT | DecT |", "|---|---:|---:|---:|---:|---:|---:|"]
            groups = [(c, [c]) for c in CLASS_ORDER]
            groups.append(("Overall (%s)" % ",".join(CONFIGS[cfgname][2]), CONFIGS[cfgname][2]))
            present = sorted({r["cls"] for r in per_seq}, key=CLASS_ORDER.index)
            if any(c not in CONFIGS[cfgname][2] for c in present) or not all(c in present for c in CONFIGS[cfgname][2]):
                groups.append(("All run (%s)" % ",".join(present), present))
            for gname, members in groups:
                rs = [r for r in per_seq if r["cls"] in members]
                if not rs:
                    continue
                done = [r for r in rs if r["complete"] and r.get("Y") is not None]
                if gname.startswith("Overall") and (len(done) < len(rs) or not all(c in present for c in members)):
                    detail.append("| %s | %d/%d | (incomplete) | | | | |" % (gname, len(done), len(rs)))
                    continue
                if not done:
                    continue
                avg = lambda k: sum(r[k] for r in done if r.get(k) is not None) / max(1, len([r for r in done if r.get(k) is not None]))
                enc = geomean([r["EncT"] for r in done])
                dec = geomean([r["DecT"] for r in done])
                line = (len(done), len(rs), fmt(avg("Y")), fmt(avg("U")), fmt(avg("V")), fmt(enc and enc * 100, 0), fmt(dec and dec * 100, 0))
                detail.append("| %s | %d/%d | %s | %s | %s | %s | %s |" % ((gname,) + line))
                if gname.startswith("Overall") or gname.startswith("All run"):
                    overview.append("| %s | %s %s | %d/%d | %s | %s | %s | %s | %s |" % ((test, cfgname, gname) + line))
                summary_csv.append(dict(test=test, cfg=cfgname, cls=gname, seq="", Y=avg("Y"), U=avg("U"), V=avg("V"), EncT=enc, DecT=dec,
                                        complete=len(done) == len(rs)))
            detail.append("")
    md += overview + [""] + detail
    # paste-ready rows for the JVET template: one row per sequence and QP, columns kbps Y U V EncT DecT
    for cfgname in cfg_used:
        for side in conf["_sides"]:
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
        w = csv.DictWriter(fp, fieldnames=["test", "cfg", "cls", "seq", "Y", "U", "V", "EncT", "DecT", "complete"])
        w.writeheader()
        w.writerows(summary_csv)
    with open(os.path.join(rep, "summary.md"), "w", encoding="utf-8") as fp:
        fp.write("\n".join(md) + "\n")
    print("\n".join(overview))
    print("\nfull tables: %s" % os.path.join(rep, "summary.md"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["build", "bench", "check", "list", "run", "report", "all"])
    ap.add_argument("--config", default="bench.json")
    ap.add_argument("--cfgs", help="AI,RA,LB,LP (default: bench.json run.cfgs, else AI,RA,LB)")
    ap.add_argument("--classes", help="e.g. B,C  (default: the CTC classes of each configuration)")
    ap.add_argument("--seqs", help="sequence names, e.g. BQMall,Cactus")
    ap.add_argument("--optional", action="store_true", help="also run the optional classes F and TGM")
    ap.add_argument("--qps", help="override QPs, e.g. 22,27,32,37")
    ap.add_argument("--frames", type=int, help="encode only this many input frames (quick check; not CTC)")
    ap.add_argument("--slots", type=int, help="parallel capacity (overrides bench.json 'slots')")
    ap.add_argument("--sides", help="which builds, e.g. anchor,B (default: anchor and every test in bench.json)")
    ap.add_argument("--tag", help="name of this run; results go to out_dir/<tag>")
    ap.add_argument("--smoke", action="store_true", help="quick pipeline test: AI, BasketballPass, 1 frame, tag 'smoke'")
    ap.add_argument("--no-decode", action="store_true", help="skip decoding (no DecT)")
    ap.add_argument("--verify", action="store_true", help="write recon + decoded YUV, compare md5, delete them")
    ap.add_argument("--force", action="store_true", help="build: rebuild even if up to date; run: re-run finished jobs")
    ap.add_argument("--dry-run", action="store_true", help="print encoder commands only")
    ap.add_argument("--method", default="pchip", choices=["pchip", "poly"])
    ap.add_argument("--time", default="user", choices=["user", "elapsed"], help="which encoder time to report")
    args = ap.parse_args()
    conf = load_config(args.config)
    run = conf["run"]
    if args.smoke:
        args.cfgs, args.seqs, args.classes, args.frames, args.tag = "AI", "BasketballPass", None, 1, args.tag or "smoke"
    else:
        # bench.json "run" gives the defaults; command line options win
        for key in ("cfgs", "classes", "seqs", "qps", "frames", "tag"):
            if getattr(args, key) is None and run.get(key) not in (None, ""):
                v = run[key]
                setattr(args, key, int(v) if key == "frames" else (",".join(map(str, v)) if isinstance(v, list) else str(v)))
    if not args.tag:
        args.tag = "quick%d" % args.frames if args.frames else "ctc"
    if args.command == "build":
        sys.exit(1 if cmd_build(conf, args) else 0)
    elif args.command == "bench":
        sys.exit(cmd_bench(conf, args))
    elif args.command == "check":
        sys.exit(1 if cmd_check(conf, args) else 0)
    elif args.command == "list":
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
