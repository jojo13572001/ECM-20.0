"""AI 16 frames (input 0, 8, ..., 120; cfg TemporalSubsampleRatio 8): anchor, B1, C1, D1 encoded in ONE batch.
Each build/QP is split into 4 segments of 4 coded frames (-fs 32k -f 32), run on a pool of workers; segments are summed
(equal frame counts: kbps and PSNR averaged). The per-segment BD-rate spread shows the noise level.
Usage: python run_ai_16f.py run [workers] | dectime [reps] | report
Finished jobs (enc.log with Total Time, dec.log, MD5 checked later) are skipped on a rerun.
"""
import os, re, statistics, subprocess, sys, time, math
from concurrent.futures import ThreadPoolExecutor
import run_ai as r1, run_ai_r4 as r4

ECM, QPS = r1.ECM, r1.QPS
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "ai_16f")
B = os.path.join(ECM, "bins")
# anchor: same stock encoder as ai_2f; stock decoder from the current source (has the single-line/adaptive split)
ENC = {"anchor": os.path.join(B, "r2_off"), "B1": os.path.join(B, "r3_B1"), "C1": os.path.join(B, "r4_C1"), "D1": os.path.join(B, "r4_D1")}
DEC = {"anchor": os.path.join(B, "r4_off"), "B1": os.path.join(B, "r3_B1"), "C1": os.path.join(B, "r4_C1"), "D1": os.path.join(B, "r4_D1")}
BUILDS = ["anchor", "B1", "C1", "D1"]
SEGS, SEG_IN = 4, 32          # 4 segments x 32 input frames -> 4 coded frames each
def sdir(b, q, s): return os.path.join(OUT, b, f"QP{q}", f"seg{s}")


def done(d):
    try:
        return "Total Time" in open(os.path.join(d, "enc.log")).read() and "Total Time" in open(os.path.join(d, "dec.log")).read()
    except OSError:
        return False


def run_one(b, q, s):
    d = sdir(b, q, s)
    if done(d): return b, q, s, None
    os.makedirs(d, exist_ok=True)
    bit, rec, drec = (os.path.join(d, n) for n in ("str.bin", "enc_rec.yuv", "dec_rec.yuv"))
    args = [os.path.join(ENC[b], "EncoderApp.exe")]
    for c in r1.CFG: args += ["-c", c]
    args += ["-i", r1.SEQ, "-b", bit, "-o", rec, "-q", str(q), "-fs", str(SEG_IN * s), "-f", str(SEG_IN)]
    t0 = time.time()
    with open(os.path.join(d, "enc.log"), "w") as lf:
        if subprocess.call(args, stdout=lf, stderr=subprocess.STDOUT): return b, q, s, "encoder failed"
    with open(os.path.join(d, "dec.log"), "w") as lf:
        if subprocess.call([os.path.join(DEC[b], "DecoderApp.exe"), "-b", bit, "-o", drec], stdout=lf, stderr=subprocess.STDOUT):
            return b, q, s, "decoder failed"
    print(f"{time.strftime('%H:%M:%S')} done {b} QP{q} seg{s} in {time.time()-t0:.0f}s", flush=True)
    return b, q, s, None


def dectime(reps=5):
    res = {}; tmp = os.path.join(OUT, "_dectime.yuv")
    for _ in range(reps):
        for q in QPS:
            for s in range(SEGS):
                for b in BUILDS:
                    t0 = time.perf_counter()
                    subprocess.run([os.path.join(DEC[b], "DecoderApp.exe"), "-b", os.path.join(sdir(b, q, s), "str.bin"), "-o", tmp],
                                   capture_output=True, check=True)
                    res.setdefault((b, q, s), []).append(time.perf_counter() - t0)
    os.remove(tmp)
    with open(os.path.join(OUT, "dectime.txt"), "w") as f:
        for (b, q, s), ts in sorted(res.items()):
            f.write(f"{b} {q} {s} {statistics.median(ts):.4f} {' '.join(f'{t:.4f}' for t in ts)}\n")


def parse(d):
    enc = open(os.path.join(d, "enc.log")).read(); decl = open(os.path.join(d, "dec.log")).read()
    m = re.search(r"Total Frames \|.*\n\s*(\d+)\s+a\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", enc)
    n = int(m.group(1)); rate, y, u, v = map(float, m.groups()[1:])
    et = float(re.search(r"Total Time:\s+([\d.]+) sec\. \[user\]", enc).group(1))
    same = r1.md5(os.path.join(d, "enc_rec.yuv")) == r1.md5(os.path.join(d, "dec_rec.yuv")) and not re.search(r"MISMATCH|ERROR", decl, re.I)
    return dict(n=n, rate=rate, y=y, u=u, v=v, et=et, md5=same, dc=r4.counters(decl))


def report():
    dt = {}
    for line in open(os.path.join(OUT, "dectime.txt")):
        b, q, s, med = line.split()[:4]; dt[(b, int(q), int(s))] = float(med)
    seg = {(b, q, s): parse(sdir(b, q, s)) for b in BUILDS for q in QPS for s in range(SEGS)}
    res = {}
    for b in BUILDS:
        for q in QPS:
            rs = [seg[(b, q, s)] for s in range(SEGS)]
            assert all(r["n"] == rs[0]["n"] for r in rs)
            res[(b, q)] = dict(n=sum(r["n"] for r in rs), **{k: statistics.mean(r[k] for r in rs) for k in ("rate", "y", "u", "v")},
                               et=sum(r["et"] for r in rs), dt=sum(dt[(b, q, s)] for s in range(SEGS)), md5=all(r["md5"] for r in rs),
                               dc=tuple(sum(r["dc"][i] for r in rs) for i in range(6)))
    gm = lambda xs: math.prod(xs) ** (1 / len(xs))
    def bd(src, b, key=None):
        g = (lambda bb, q: src[(bb, q) if key is None else (bb, q, key)])
        return [r1.bd_rate([g("anchor", q)["rate"] for q in QPS], [g("anchor", q)[c] for q in QPS],
                           [g(b, q)["rate"] for q in QPS], [g(b, q)[c] for q in QPS]) for c in "yuv"]
    L = [f"AI, BasketballPass 416x240, 16 coded frames (input 0, 8, ..., 120), QP {QPS}; anchor, B1, C1, D1 encoded in ONE batch",
         f"(4 segments x 4 frames, -fs 0/32/64/96 -f 32). DecT: sum over segments, median of interleaved reps. Counters: decoder side, luma DIMD.", "",
         f"{'build':6} {'QP':>3} {'fr':>3} {'kbps':>8} {'Y':>8} {'U':>8} {'V':>8} {'EncT[s]':>8} {'DecT[s]':>7} {'calls':>6} {'grad':>8} "
         f"{'1L calls':>8} {'1L grad':>8} {'ad calls':>8} {'ad grad':>8} MD5"]
    for b in BUILDS:
        for q in QPS:
            r = res[(b, q)]; c = r["dc"]
            L.append(f"{b:6} {q:>3} {r['n']:>3} {r['rate']:>8.2f} {r['y']:>8.4f} {r['u']:>8.4f} {r['v']:>8.4f} {r['et']:>8.1f} {r['dt']:>7.3f} "
                     f"{c[0]:>6} {c[1]:>8} {c[2]:>8} {c[3]:>8} {c[4]:>8} {c[5]:>8} {'OK' if r['md5'] else 'MISMATCH'}")
    S = lambda b, i: sum(res[(b, q)]["dc"][i] for q in QPS)
    L += ["", f"{'vs anchor':9} {'Y':>7} {'U':>7} {'V':>7} {'EncT':>7} {'DecT':>7} {'grad':>7} {'1L grad':>8} {'ad grad':>8} {'1L g/call':>9} {'ad g/call':>9}  MD5"]
    for b in BUILDS[1:]:
        y, u, v = bd(res, b); pc = lambda i: S(b, i) / S("anchor", i) * 100
        per = lambda g, c: (S(b, g) / S(b, c)) / (S("anchor", g) / S("anchor", c)) * 100
        L.append(f"{b:9} {y:>6.2f}% {u:>6.2f}% {v:>6.2f}% {gm([res[(b,q)]['et']/res[('anchor',q)]['et'] for q in QPS])*100:>6.1f}% "
                 f"{gm([res[(b,q)]['dt']/res[('anchor',q)]['dt'] for q in QPS])*100:>6.1f}% {pc(1):>6.1f}% {pc(3):>7.1f}% {pc(5):>7.1f}% "
                 f"{per(3,2):>8.1f}% {per(5,4):>8.1f}%  {'OK' if all(res[(b,q)]['md5'] for q in QPS) else 'FAIL'}")
    L += ["", "Per-segment Y BD-rate (each segment: 4 frames, its own anchor segment) -> noise level", f"{'':9} " + " ".join(f"{'seg'+str(s):>7}" for s in range(SEGS)) + f" {'mean':>7} {'sd':>7}"]
    for b in BUILDS[1:]:
        ys = [bd(seg, b, s)[0] for s in range(SEGS)]
        L.append(f"{b:9} " + " ".join(f"{x:>6.2f}%" for x in ys) + f" {statistics.mean(ys):>6.2f}% {statistics.stdev(ys):>6.2f}%")
    txt = "\n".join(L); open(os.path.join(OUT, "summary.txt"), "w").write(txt + "\n"); print(txt)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        workers = int(sys.argv[2]) if len(sys.argv) > 2 else 12
        # longest (low QP) first; builds interleaved so every build sees the same load over time
        jobs = [(b, q, s) for q in QPS for s in range(SEGS) for b in BUILDS]
        with ThreadPoolExecutor(workers) as ex:
            errs = [r for r in ex.map(lambda j: run_one(*j), jobs) if r[3]]
        print("FAILED", errs) if errs else print("ALL DONE")
    elif cmd == "dectime": dectime(int(sys.argv[2]) if len(sys.argv) > 2 else 5)
    elif cmd == "report": report()
