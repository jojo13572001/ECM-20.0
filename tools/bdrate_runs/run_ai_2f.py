"""AI 2 frames (input frames 0 and 8: -f 16 with the cfg's TemporalSubsampleRatio 8): anchor vs B1, encoded in one batch.
Usage: python run_ai_2f.py run | dectime [reps] | report
"""
import os, re, statistics, subprocess, sys, time, math
from concurrent.futures import ThreadPoolExecutor
import run_ai as r1, run_ai_r2 as r2

ECM, QPS = r1.ECM, r1.QPS
FRAMES_ARG = 16   # -> 2 coded frames
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "ai_2f")
BIN = {"anchor": os.path.join(ECM, "bins", "r2_off"), "B1": os.path.join(ECM, "bins", "r3_B1")}
BUILDS = ["anchor", "B1"]


def run_one(b, q):
    d = os.path.join(OUT, b, f"QP{q}"); os.makedirs(d, exist_ok=True)
    bit, rec, drec = (os.path.join(d, n) for n in ("str.bin", "enc_rec.yuv", "dec_rec.yuv"))
    args = [os.path.join(BIN[b], "EncoderApp.exe")]
    for c in r1.CFG: args += ["-c", c]
    args += ["-i", r1.SEQ, "-b", bit, "-o", rec, "-q", str(q), "-f", str(FRAMES_ARG)]
    t0 = time.time()
    with open(os.path.join(d, "enc.log"), "w") as lf:
        if subprocess.call(args, stdout=lf, stderr=subprocess.STDOUT): return b, q, "encoder failed"
    with open(os.path.join(d, "dec.log"), "w") as lf:
        if subprocess.call([os.path.join(BIN[b], "DecoderApp.exe"), "-b", bit, "-o", drec], stdout=lf, stderr=subprocess.STDOUT):
            return b, q, "decoder failed"
    print(f"done {b} QP{q} in {time.time()-t0:.0f}s", flush=True)
    return b, q, None


def dectime(reps=7):
    res = {}; tmp = os.path.join(OUT, "_dectime.yuv")
    for _ in range(reps):
        for b in BUILDS:
            for q in QPS:
                t0 = time.perf_counter()
                subprocess.run([os.path.join(BIN[b], "DecoderApp.exe"), "-b", os.path.join(OUT, b, f"QP{q}", "str.bin"), "-o", tmp],
                               capture_output=True, check=True)
                res.setdefault((b, q), []).append(time.perf_counter() - t0)
    os.remove(tmp)
    with open(os.path.join(OUT, "dectime.txt"), "w") as f:
        for (b, q), ts in sorted(res.items()):
            f.write(f"{b} {q} {statistics.median(ts):.4f} {' '.join(f'{t:.4f}' for t in ts)}\n")


def parse(b, q):
    d = os.path.join(OUT, b, f"QP{q}")
    enc = open(os.path.join(d, "enc.log")).read(); decl = open(os.path.join(d, "dec.log")).read()
    m = re.search(r"Total Frames \|.*\n\s*(\d+)\s+a\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", enc)
    n = int(m.group(1)); rate, y, u, v = map(float, m.groups()[1:])
    et = float(re.search(r"Total Time:\s+([\d.]+) sec\. \[user\]", enc).group(1))
    same = r1.md5(os.path.join(d, "enc_rec.yuv")) == r1.md5(os.path.join(d, "dec_rec.yuv")) and not re.search(r"MISMATCH|ERROR", decl, re.I)
    return dict(n=n, rate=rate, y=y, u=u, v=v, et=et, md5=same, dc=r2.counter(decl))


def report():
    dt = {}
    for line in open(os.path.join(OUT, "dectime.txt")):
        b, q, med = line.split()[:3]; dt[(b, int(q))] = float(med)
    res = {b: {q: parse(b, q) for q in QPS} for b in BUILDS}
    a, t = res["anchor"], res["B1"]
    L = [f"AI, BasketballPass 416x240, 2 coded frames (input 0 and 8), QP {QPS}; anchor and B1 encoded in one batch", "",
         f"{'build':6} {'QP':>3} {'frames':>6} {'kbps':>9} {'Y':>8} {'U':>8} {'V':>8} {'EncT[s]':>8} {'DecT[s]':>8} {'calls':>6} {'grad':>7} MD5"]
    for b in BUILDS:
        for q in QPS:
            r = res[b][q]
            L.append(f"{b:6} {q:>3} {r['n']:>6} {r['rate']:>9.2f} {r['y']:>8.4f} {r['u']:>8.4f} {r['v']:>8.4f} {r['et']:>8.1f} {dt[(b,q)]:>8.3f} "
                     f"{r['dc'][0]:>6} {r['dc'][1]:>7} {'OK' if r['md5'] else 'MISMATCH'}")
    ar = [a[q]["rate"] for q in QPS]; tr = [t[q]["rate"] for q in QPS]
    bd = [r1.bd_rate(ar, [a[q][c] for q in QPS], tr, [t[q][c] for q in QPS]) for c in "yuv"]
    g = sum(t[q]["dc"][1] for q in QPS); ag = sum(a[q]["dc"][1] for q in QPS)
    c = sum(t[q]["dc"][0] for q in QPS); ac = sum(a[q]["dc"][0] for q in QPS)
    gm = lambda xs: math.prod(xs) ** (1 / len(xs))
    L += ["", f"B1 vs anchor: Y {bd[0]:.2f}%  U {bd[1]:.2f}%  V {bd[2]:.2f}%  EncT {gm([t[q]['et']/a[q]['et'] for q in QPS])*100:.1f}%  "
          f"DecT {gm([dt[('B1',q)]/dt[('anchor',q)] for q in QPS])*100:.1f}%  DIMD grad {g/ag*100:.1f}%  grad/call {(g/c)/(ag/ac)*100:.1f}%  "
          f"MD5 {'OK' if all(res[b][q]['md5'] for b in BUILDS for q in QPS) else 'FAIL'}"]
    txt = "\n".join(L); open(os.path.join(OUT, "summary.txt"), "w").write(txt + "\n"); print(txt)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        jobs = [(b, q) for q in QPS for b in BUILDS]
        with ThreadPoolExecutor(len(jobs)) as ex:
            errs = [r for r in ex.map(lambda j: run_one(*j), jobs) if r[2]]
        print("FAILED", errs) if errs else print("ALL DONE")
    elif cmd == "dectime": dectime(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
    elif cmd == "report": report()
