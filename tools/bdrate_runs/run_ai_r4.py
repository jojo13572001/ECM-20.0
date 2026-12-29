"""Round 4: C1 = C on the single-line DIMD path only (I slice, luma area < 128: 3x3 -> 2x2, 2x2 stays, step 1);
adaptive HoG and chroma stock ECM-20.0. AI 2 frames (input 0 and 8), same setup as ai_2f; anchor and B1 reused from ai_2f.
D1 = D on the single-line path only (2x2 and step 2); adaptive HoG and chroma stock.
Usage: python run_ai_r4.py run C1|D1 | split | dectime [reps] | report
  run     encode + decode one build at 4 QPs (4 in parallel)
  split   decode the ai_2f anchor bitstreams with bins/r4_off (stock, current source) for the single-line/adaptive counter split
  dectime decoder timing, anchor / B1 / C1 interleaved in one batch
"""
import os, re, statistics, subprocess, sys, time, math
from concurrent.futures import ThreadPoolExecutor
import run_ai as r1, run_ai_2f as r2f

ECM, QPS = r1.ECM, r1.QPS
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "ai_2f")          # anchor, B1
OUT = os.path.join(HERE, "ai_2f_r4")       # C1, anchor split
BIN = {"anchor": os.path.join(ECM, "bins", "r2_off"), "B1": os.path.join(ECM, "bins", "r3_B1"), "C1": os.path.join(ECM, "bins", "r4_C1"),
       "D1": os.path.join(ECM, "bins", "r4_D1")}
OFF_DEC = os.path.join(ECM, "bins", "r4_off", "DecoderApp.exe")
BUILDS = ["anchor", "B1", "C1", "D1"]
NEW = ("C1", "D1")   # encoded in this round, each in its own batch
def bdir(b, q): return os.path.join(OUT if b in NEW else SRC, b, f"QP{q}")


def run_one(b, q):
    d = bdir(b, q); os.makedirs(d, exist_ok=True)
    bit, rec, drec = (os.path.join(d, n) for n in ("str.bin", "enc_rec.yuv", "dec_rec.yuv"))
    args = [os.path.join(BIN[b], "EncoderApp.exe")]
    for c in r1.CFG: args += ["-c", c]
    args += ["-i", r1.SEQ, "-b", bit, "-o", rec, "-q", str(q), "-f", str(r2f.FRAMES_ARG)]
    t0 = time.time()
    with open(os.path.join(d, "enc.log"), "w") as lf:
        if subprocess.call(args, stdout=lf, stderr=subprocess.STDOUT): return q, "encoder failed"
    with open(os.path.join(d, "dec.log"), "w") as lf:
        if subprocess.call([os.path.join(BIN[b], "DecoderApp.exe"), "-b", bit, "-o", drec], stdout=lf, stderr=subprocess.STDOUT):
            return q, "decoder failed"
    print(f"done {b} QP{q} in {time.time()-t0:.0f}s", flush=True)
    return q, None


def split():
    for q in QPS:
        d = os.path.join(OUT, "anchor_split", f"QP{q}"); os.makedirs(d, exist_ok=True)
        rec = os.path.join(d, "dec_rec.yuv")
        with open(os.path.join(d, "dec.log"), "w") as lf:
            subprocess.check_call([OFF_DEC, "-b", os.path.join(bdir("anchor", q), "str.bin"), "-o", rec], stdout=lf, stderr=subprocess.STDOUT)
        same = r1.md5(rec) == r1.md5(os.path.join(bdir("anchor", q), "dec_rec.yuv"))
        tot = counters(open(os.path.join(d, "dec.log")).read())
        old = counters(open(os.path.join(bdir("anchor", q), "dec.log")).read())
        print(f"anchor QP{q}: r4_off output == anchor dec_rec {same}; totals {tot[:2]} vs r2_off {old[:2]}")
        os.remove(rec)


def counters(text):
    """(calls, grad, single calls, single grad, adaptive calls, adaptive grad); split None if not printed"""
    m = re.search(r"\[DIMD counter\] luma DIMD calls: (\d+), gradient evaluations: (\d+)", text)
    s = re.search(r"single-line calls: (\d+), gradient evaluations: (\d+); adaptive calls: (\d+), gradient evaluations: (\d+)", text)
    return (int(m.group(1)), int(m.group(2))) + (tuple(map(int, s.groups())) if s else (None,) * 4)


def dectime(reps=7):
    res = {}; tmp = os.path.join(OUT, "_dectime.yuv")
    for _ in range(reps):
        for b in BUILDS:
            for q in QPS:
                t0 = time.perf_counter()
                subprocess.run([os.path.join(BIN[b], "DecoderApp.exe"), "-b", os.path.join(bdir(b, q), "str.bin"), "-o", tmp],
                               capture_output=True, check=True)
                res.setdefault((b, q), []).append(time.perf_counter() - t0)
    os.remove(tmp)
    with open(os.path.join(OUT, "dectime.txt"), "w") as f:
        for (b, q), ts in sorted(res.items()):
            f.write(f"{b} {q} {statistics.median(ts):.4f} {' '.join(f'{t:.4f}' for t in ts)}\n")


def parse(b, q):
    d = bdir(b, q)
    enc = open(os.path.join(d, "enc.log")).read(); decl = open(os.path.join(d, "dec.log")).read()
    m = re.search(r"Total Frames \|.*\n\s*(\d+)\s+a\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", enc)
    n = int(m.group(1)); rate, y, u, v = map(float, m.groups()[1:])
    et = float(re.search(r"Total Time:\s+([\d.]+) sec\. \[user\]", enc).group(1))
    same = r1.md5(os.path.join(d, "enc_rec.yuv")) == r1.md5(os.path.join(d, "dec_rec.yuv")) and not re.search(r"MISMATCH|ERROR", decl, re.I)
    c = counters(decl)
    if b == "anchor":   # r2_off predates the split line: take the split from the r4_off re-decode (same output, checked by split)
        s = counters(open(os.path.join(OUT, "anchor_split", f"QP{q}", "dec.log")).read())
        assert s[:2] == c[:2], (q, s, c)
        c = s
    return dict(n=n, rate=rate, y=y, u=u, v=v, et=et, md5=same, dc=c)


def report():
    dt = {}
    for line in open(os.path.join(OUT, "dectime.txt")):
        b, q, med = line.split()[:3]; dt[(b, int(q))] = float(med)
    res = {b: {q: parse(b, q) for q in QPS} for b in BUILDS}
    a = res["anchor"]; gm = lambda xs: math.prod(xs) ** (1 / len(xs))
    L = [f"AI, BasketballPass 416x240, 2 coded frames (input 0 and 8), QP {QPS}. anchor/B1 encoded together (ai_2f); C1 and D1 encoded later, each in its own batch.",
         "DecT: one interleaved batch (anchor, B1, C1, D1), median of 7. Counters: decoder side, luma DIMD.", "",
         f"{'build':6} {'QP':>3} {'fr':>3} {'kbps':>8} {'Y':>8} {'U':>8} {'V':>8} {'EncT[s]':>8} {'DecT[s]':>7} {'calls':>6} {'grad':>7} "
         f"{'1L calls':>8} {'1L grad':>7} {'ad calls':>8} {'ad grad':>7} MD5"]
    for b in BUILDS:
        for q in QPS:
            r = res[b][q]; c = r["dc"]
            L.append(f"{b:6} {q:>3} {r['n']:>3} {r['rate']:>8.2f} {r['y']:>8.4f} {r['u']:>8.4f} {r['v']:>8.4f} {r['et']:>8.1f} {dt[(b,q)]:>7.3f} "
                     f"{c[0]:>6} {c[1]:>7} {c[2]:>8} {c[3]:>7} {c[4]:>8} {c[5]:>7} {'OK' if r['md5'] else 'MISMATCH'}")
    S = lambda b, i: sum(res[b][q]["dc"][i] for q in QPS)
    L += ["", f"{'vs anchor':9} {'Y':>7} {'U':>7} {'V':>7} {'EncT':>7} {'DecT':>7} {'grad':>7} {'1L grad':>8} {'ad grad':>8} {'1L g/call':>9} {'ad g/call':>9}  MD5"]
    for b in ("B1", "C1", "D1"):
        t = res[b]; ar = [a[q]["rate"] for q in QPS]; tr = [t[q]["rate"] for q in QPS]
        bd = [r1.bd_rate(ar, [a[q][c] for q in QPS], tr, [t[q][c] for q in QPS]) for c in "yuv"]
        pc = lambda i: S(b, i) / S("anchor", i) * 100
        per = lambda g, c: (S(b, g) / S(b, c)) / (S("anchor", g) / S("anchor", c)) * 100
        L.append(f"{b:9} {bd[0]:>6.2f}% {bd[1]:>6.2f}% {bd[2]:>6.2f}% {gm([t[q]['et']/a[q]['et'] for q in QPS])*100:>6.1f}% "
                 f"{gm([dt[(b,q)]/dt[('anchor',q)] for q in QPS])*100:>6.1f}% {pc(1):>6.1f}% {pc(3):>7.1f}% {pc(5):>7.1f}% "
                 f"{per(3,2):>8.1f}% {per(5,4):>8.1f}%  {'OK' if all(t[q]['md5'] for q in QPS) else 'FAIL'}")
    L += ["", "C1/D1 EncT is against the ai_2f anchor from another batch (8 encodes in parallel there, 4 in each new batch): reference only."]
    txt = "\n".join(L); open(os.path.join(OUT, "summary.txt"), "w").write(txt + "\n"); print(txt)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        with ThreadPoolExecutor(len(QPS)) as ex:
            errs = [r for r in ex.map(lambda q: run_one(sys.argv[2], q), QPS) if r[1]]
        print("FAILED", errs) if errs else print("ALL DONE")
    elif cmd == "split": split()
    elif cmd == "dectime": dectime(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
    elif cmd == "report": report()
