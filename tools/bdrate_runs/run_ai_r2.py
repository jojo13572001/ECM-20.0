"""Round 2 (new dimd_subsampling_ecm20.patch, 12/23 definitions): B, C, D vs round-1 anchor.

Usage:
  python run_ai_r2.py run [workers]   # encode+decode r2_B/r2_C/r2_D, QP 22/27/32/37, AI 1 frame
  python run_ai_r2.py check_off       # decode round-1 anchor bitstreams with the new all-off decoder (MD5 + DIMD counter)
  python run_ai_r2.py dectime [reps]  # re-time decoding of anchor/B/C/D bitstreams sequentially (median of reps)
  python run_ai_r2.py report
"""
import os, re, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
import run_ai as r1

ECM, SEQ, CFG, QPS, FRAMES = r1.ECM, r1.SEQ, r1.CFG, r1.QPS, r1.FRAMES
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "ai_1f_r2")
ANCHOR = os.path.join(HERE, "ai_1f", "anchor")
BUILDS = ["B", "C", "D"]


def bdir(b): return ANCHOR if b == "anchor" else os.path.join(OUT, b)
def exe(b, name): return os.path.join(ECM, "bins", "r2_" + ("off" if b == "anchor" else b), name)
TIMING = os.path.join(OUT, "timing")  # anchor/B/C/D re-encoded together (16 jobs at once) for a fair encoder-time ratio


def run_one(b, qp, root=None):
    d = os.path.join(root or OUT, b, f"QP{qp}"); os.makedirs(d, exist_ok=True)
    bit, rec, drec = (os.path.join(d, n) for n in ("str.bin", "enc_rec.yuv", "dec_rec.yuv"))
    args = [exe(b, "EncoderApp.exe")]
    for c in CFG: args += ["-c", c]
    args += ["-i", SEQ, "-b", bit, "-o", rec, "-q", str(qp), "-f", str(FRAMES)]
    t0 = time.time()
    with open(os.path.join(d, "enc.log"), "w") as lf:
        if subprocess.call(args, stdout=lf, stderr=subprocess.STDOUT): return b, qp, "encoder failed"
    with open(os.path.join(d, "dec.log"), "w") as lf:
        if subprocess.call([exe(b, "DecoderApp.exe"), "-b", bit, "-o", drec], stdout=lf, stderr=subprocess.STDOUT):
            return b, qp, "decoder failed"
    print(f"done {b} QP{qp} in {time.time()-t0:.0f}s", flush=True)
    return b, qp, None


def counter(text):
    m = re.search(r"\[DIMD counter\] luma DIMD calls: (\d+), gradient evaluations: (\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def check_off():
    d0 = os.path.join(OUT, "off_check"); ok = True
    for q in QPS:
        d = os.path.join(d0, f"QP{q}"); os.makedirs(d, exist_ok=True)
        out = subprocess.run([exe("off", "DecoderApp.exe"), "-b", os.path.join(ANCHOR, f"QP{q}", "str.bin"),
                              "-o", os.path.join(d, "dec_rec.yuv")], capture_output=True, text=True).stdout
        open(os.path.join(d, "dec.log"), "w").write(out)
        same = r1.md5(os.path.join(d, "dec_rec.yuv")) == r1.md5(os.path.join(ANCHOR, f"QP{q}", "dec_rec.yuv"))
        old = counter(open(os.path.join(ANCHOR, f"QP{q}", "dec.log")).read())
        new = counter(out)
        print(f"QP{q}: new all-off decoder output == anchor recon: {same}; DIMD counter old {old} new {new}")
        ok &= same and old == new
    print("ALL-OFF CHECK", "OK" if ok else "FAIL")


def dectime(reps=7):
    res = {}
    for rep in range(reps):
        for b in ["anchor"] + BUILDS:          # interleave builds so drift hits all equally
            for q in QPS:
                d = os.path.join(bdir(b), f"QP{q}")
                dec = exe("off" if b == "anchor" else b, "DecoderApp.exe")
                tmp = os.path.join(OUT, "_dectime.yuv")
                t0 = time.perf_counter()
                subprocess.run([dec, "-b", os.path.join(d, "str.bin"), "-o", tmp], capture_output=True, check=True)
                res.setdefault((b, q), []).append(time.perf_counter() - t0)
    os.remove(tmp)
    with open(os.path.join(OUT, "dectime.txt"), "w") as f:
        for (b, q), ts in sorted(res.items()):
            f.write(f"{b} {q} {statistics.median(ts):.4f} {' '.join(f'{t:.4f}' for t in ts)}\n")
    print(open(os.path.join(OUT, "dectime.txt")).read())


def parse(b, q):
    d = os.path.join(bdir(b), f"QP{q}")
    enc = open(os.path.join(d, "enc.log")).read(); decl = open(os.path.join(d, "dec.log")).read()
    m = re.search(r"Total Frames \|.*\n\s*\d+\s+a\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", enc)
    rate, y, u, v = map(float, m.groups())
    # encoder time from the joint timing run (anchor/B/C/D encoded at the same time, same machine state)
    tenc = open(os.path.join(TIMING, b, f"QP{q}", "enc.log")).read()
    et = float(re.search(r"Total Time:\s+([\d.]+) sec\. \[user\]", tenc).group(1))
    same = r1.md5(os.path.join(d, "enc_rec.yuv")) == r1.md5(os.path.join(d, "dec_rec.yuv"))
    same = same and not re.search(r"MISMATCH|ERROR", decl, re.I)
    return dict(rate=rate, y=y, u=u, v=v, et=et, md5=same, dc=counter(decl), ec=counter(enc))


def report():
    import math
    dt = {}
    for line in open(os.path.join(OUT, "dectime.txt")):
        b, q, med = line.split()[:3]; dt[(b, int(q))] = float(med)
    res = {b: {q: parse(b, q) for q in QPS} for b in ["anchor"] + BUILDS}
    gm = lambda xs: math.prod(xs) ** (1 / len(xs))
    L = [f"AI, BasketballPass 416x240, {FRAMES} frame, QP {QPS}; anchor = round-1 ECM-20.0 anchor (ai_1f/anchor)", "",
         f"{'build':6} {'QP':>3} {'kbps':>9} {'Y':>8} {'U':>8} {'V':>8} {'EncT[s]':>9} {'DecT[s]':>8} {'dec calls':>9} {'dec grad':>9} MD5"]
    for b in ["anchor"] + BUILDS:
        for q in QPS:
            r = res[b][q]
            L.append(f"{b:6} {q:>3} {r['rate']:>9.2f} {r['y']:>8.4f} {r['u']:>8.4f} {r['v']:>8.4f} {r['et']:>9.1f} "
                     f"{dt[(b, q)]:>8.3f} {r['dc'][0]:>9} {r['dc'][1]:>9} {'OK' if r['md5'] else 'MISMATCH'}")
    a = res["anchor"]; ar = [a[q]["rate"] for q in QPS]
    adg = sum(a[q]["dc"][1] for q in QPS); adc = sum(a[q]["dc"][0] for q in QPS)
    L += ["", "vs anchor: BD-rate (negative = gain); EncT/DecT = geometric mean over QPs of time ratios; "
          "DIMD grad = decoder gradient evaluations summed over 4 QPs, % of anchor",
          f"{'build':6} {'Y':>8} {'U':>8} {'V':>8} {'EncT':>7} {'DecT':>7} {'DIMDgrad':>9} {'grad/call':>10} {'MD5':>4}"]
    for b in BUILDS:
        t = res[b]; tr = [t[q]["rate"] for q in QPS]
        bd = [r1.bd_rate(ar, [a[q][c] for q in QPS], tr, [t[q][c] for q in QPS]) for c in "yuv"]
        g = sum(t[q]["dc"][1] for q in QPS); c = sum(t[q]["dc"][0] for q in QPS)
        L.append(f"{b:6} {bd[0]:>7.2f}% {bd[1]:>7.2f}% {bd[2]:>7.2f}% "
                 f"{gm([t[q]['et']/a[q]['et'] for q in QPS])*100:>6.1f}% {gm([dt[(b,q)]/dt[('anchor',q)] for q in QPS])*100:>6.1f}% "
                 f"{g/adg*100:>8.1f}% {(g/c)/(adg/adc)*100:>9.1f}% {'OK' if all(t[q]['md5'] for q in QPS) else 'FAIL':>4}")
    L.append(f"anchor: dec {adc} calls / {adg} grad evals ({adg/adc:.2f} per call); MD5 {'OK' if all(a[q]['md5'] for q in QPS) else 'FAIL'}")
    txt = "\n".join(L); open(os.path.join(OUT, "summary.txt"), "w").write(txt + "\n"); print(txt)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        w = int(sys.argv[2]) if len(sys.argv) > 2 else 12
        jobs = [(b, q) for q in QPS for b in BUILDS]
        with ThreadPoolExecutor(w) as ex:
            errs = [r for r in ex.map(lambda j: run_one(*j), jobs) if r[2]]
        print("FAILED", errs) if errs else print("ALL DONE")
    elif cmd == "timing":
        jobs = [(b, q) for q in QPS for b in ["anchor"] + BUILDS]
        with ThreadPoolExecutor(len(jobs)) as ex:
            errs = [r for r in ex.map(lambda j: run_one(*j, root=TIMING), jobs) if r[2]]
        print("FAILED", errs) if errs else print("ALL DONE")
    elif cmd == "check_off": check_off()
    elif cmd == "dectime": dectime(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
    elif cmd == "report": report()
