"""Round 3: B1 = B on the single-line DIMD path only (adaptive HoG stock ECM-20.0). vs round-1 anchor.
Usage: python run_ai_r3.py run | dectime [reps] | report
"""
import os, re, statistics, subprocess, sys, time, math
from concurrent.futures import ThreadPoolExecutor
import run_ai as r1, run_ai_r2 as r2

ECM, QPS = r1.ECM, r1.QPS
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "ai_1f_r3")
ANCHOR = os.path.join(HERE, "ai_1f", "anchor")
DEC = {"anchor": os.path.join(ECM, "bins", "r2_off", "DecoderApp.exe"), "B1": os.path.join(ECM, "bins", "r3_B1", "DecoderApp.exe")}
ENC = os.path.join(ECM, "bins", "r3_B1", "EncoderApp.exe")
def bdir(b): return ANCHOR if b == "anchor" else os.path.join(OUT, b)


def run_one(q):
    d = os.path.join(OUT, "B1", f"QP{q}"); os.makedirs(d, exist_ok=True)
    bit, rec, drec = (os.path.join(d, n) for n in ("str.bin", "enc_rec.yuv", "dec_rec.yuv"))
    args = [ENC]
    for c in r1.CFG: args += ["-c", c]
    args += ["-i", r1.SEQ, "-b", bit, "-o", rec, "-q", str(q), "-f", str(r1.FRAMES)]
    t0 = time.time()
    with open(os.path.join(d, "enc.log"), "w") as lf:
        if subprocess.call(args, stdout=lf, stderr=subprocess.STDOUT): return q, "encoder failed"
    with open(os.path.join(d, "dec.log"), "w") as lf:
        if subprocess.call([DEC["B1"], "-b", bit, "-o", drec], stdout=lf, stderr=subprocess.STDOUT): return q, "decoder failed"
    print(f"done B1 QP{q} in {time.time()-t0:.0f}s", flush=True)
    return q, None


def dectime(reps=7):
    res = {}; tmp = os.path.join(OUT, "_dectime.yuv")
    for _ in range(reps):
        for b in ("anchor", "B1"):
            for q in QPS:
                t0 = time.perf_counter()
                subprocess.run([DEC[b], "-b", os.path.join(bdir(b), f"QP{q}", "str.bin"), "-o", tmp], capture_output=True, check=True)
                res.setdefault((b, q), []).append(time.perf_counter() - t0)
    os.remove(tmp)
    with open(os.path.join(OUT, "dectime.txt"), "w") as f:
        for (b, q), ts in sorted(res.items()):
            f.write(f"{b} {q} {statistics.median(ts):.4f} {' '.join(f'{t:.4f}' for t in ts)}\n")


def parse(b, q):
    d = os.path.join(bdir(b), f"QP{q}")
    enc = open(os.path.join(d, "enc.log")).read(); decl = open(os.path.join(d, "dec.log")).read()
    m = re.search(r"Total Frames \|.*\n\s*\d+\s+a\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", enc)
    rate, y, u, v = map(float, m.groups())
    et = float(re.search(r"Total Time:\s+([\d.]+) sec\. \[user\]", enc).group(1))
    same = r1.md5(os.path.join(d, "enc_rec.yuv")) == r1.md5(os.path.join(d, "dec_rec.yuv")) and not re.search(r"MISMATCH|ERROR", decl, re.I)
    sp = re.search(r"single-line calls: (\d+), gradient evaluations: (\d+); adaptive calls: (\d+), gradient evaluations: (\d+)", decl)
    return dict(rate=rate, y=y, u=u, v=v, et=et, md5=same, dc=r2.counter(decl), split=tuple(map(int, sp.groups())) if sp else None)


def report():
    dt = {}
    for line in open(os.path.join(OUT, "dectime.txt")):
        b, q, med = line.split()[:3]; dt[(b, int(q))] = float(med)
    res = {b: {q: parse(b, q) for q in QPS} for b in ("anchor", "B1")}
    a, t = res["anchor"], res["B1"]
    L = [f"AI, BasketballPass 416x240, 1 frame, QP {QPS}; B1 = template step 2 on the single-line DIMD path only; anchor = round-1 ECM-20.0", "",
         f"{'build':6} {'QP':>3} {'kbps':>9} {'Y':>8} {'U':>8} {'V':>8} {'DecT[s]':>8} {'calls':>6} {'grad':>7} {'single calls/grad':>18} {'adaptive calls/grad':>20} MD5"]
    for b in ("anchor", "B1"):
        for q in QPS:
            r = res[b][q]; s = r["split"]
            L.append(f"{b:6} {q:>3} {r['rate']:>9.2f} {r['y']:>8.4f} {r['u']:>8.4f} {r['v']:>8.4f} {dt[(b,q)]:>8.3f} {r['dc'][0]:>6} {r['dc'][1]:>7} "
                     f"{(f'{s[0]}/{s[1]}' if s else '-'):>18} {(f'{s[2]}/{s[3]}' if s else '-'):>20} {'OK' if r['md5'] else 'MISMATCH'}")
    ar = [a[q]["rate"] for q in QPS]; tr = [t[q]["rate"] for q in QPS]
    bd = [r1.bd_rate(ar, [a[q][c] for q in QPS], tr, [t[q][c] for q in QPS]) for c in "yuv"]
    g = sum(t[q]["dc"][1] for q in QPS); ag = sum(a[q]["dc"][1] for q in QPS)
    c = sum(t[q]["dc"][0] for q in QPS); ac = sum(a[q]["dc"][0] for q in QPS)
    gm = lambda xs: math.prod(xs) ** (1 / len(xs))
    L += ["", f"B1 vs anchor: Y {bd[0]:.2f}%  U {bd[1]:.2f}%  V {bd[2]:.2f}%  DecT {gm([dt[('B1',q)]/dt[('anchor',q)] for q in QPS])*100:.1f}%  "
          f"DIMD grad {g/ag*100:.1f}%  grad/call {(g/c)/(ag/ac)*100:.1f}%  MD5 {'OK' if all(t[q]['md5'] for q in QPS) else 'FAIL'}"]
    txt = "\n".join(L); open(os.path.join(OUT, "summary.txt"), "w").write(txt + "\n"); print(txt)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        with ThreadPoolExecutor(len(QPS)) as ex:
            errs = [r for r in ex.map(run_one, QPS) if r[1]]
        print("FAILED", errs) if errs else print("ALL DONE")
    elif cmd == "dectime": dectime(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
    elif cmd == "report": report()
