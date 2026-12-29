"""Run AI 1-frame encodes/decodes for anchor + A..E, check MD5, compute BD-rate.

Usage: python run_ai.py [workers]
Outputs go to ./ai_1f/<build>/QP<qp>/ ; summary in ./ai_1f/summary.txt
"""
import hashlib, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

ECM = r"C:\Users\STE\Documents\git\ECM"
SEQ = r"C:\Users\STE\Videos\BasketballPass_416x240_50.yuv"
CFG = [os.path.join(ECM, "cfg", "encoder_intra_ecm.cfg"),
       os.path.join(ECM, "cfg", "per-sequence", "BasketballPass.cfg")]
BUILDS = ["anchor", "A", "B", "C", "D", "E"]
QPS = [22, 27, 32, 37]
FRAMES = 1
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ai_1f")


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_one(build, qp):
    d = os.path.join(OUT, build, f"QP{qp}")
    os.makedirs(d, exist_ok=True)
    enc = os.path.join(ECM, "bins", build, "EncoderApp.exe")
    dec = os.path.join(ECM, "bins", build, "DecoderApp.exe")
    bit, rec, drec = (os.path.join(d, n) for n in ("str.bin", "enc_rec.yuv", "dec_rec.yuv"))
    args = [enc]
    for c in CFG:
        args += ["-c", c]
    args += ["-i", SEQ, "-b", bit, "-o", rec, "-q", str(qp), "-f", str(FRAMES)]
    t0 = time.time()
    with open(os.path.join(d, "enc.log"), "w") as lf:
        rc = subprocess.call(args, stdout=lf, stderr=subprocess.STDOUT)
    if rc:
        return build, qp, f"encoder rc={rc}"
    with open(os.path.join(d, "dec.log"), "w") as lf:
        rc = subprocess.call([dec, "-b", bit, "-o", drec], stdout=lf, stderr=subprocess.STDOUT)
    if rc:
        return build, qp, f"decoder rc={rc}"
    print(f"done {build} QP{qp} in {time.time()-t0:.0f}s", flush=True)
    return build, qp, None


def parse(build, qp):
    d = os.path.join(OUT, build, f"QP{qp}")
    enc = open(os.path.join(d, "enc.log")).read()
    decl = open(os.path.join(d, "dec.log")).read()
    m = re.search(r"Total Frames \|.*\n\s*\d+\s+a\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", enc)
    rate, y, u, v = map(float, m.groups())
    et = float(re.search(r"Total Time:\s+([\d.]+) sec\. \[user\]", enc).group(1))
    dt = float(re.search(r"Total Time:\s+([\d.]+) sec", decl).group(1))
    same = md5(os.path.join(d, "enc_rec.yuv")) == md5(os.path.join(d, "dec_rec.yuv"))
    hash_err = bool(re.search(r"MISMATCH|ERROR", decl, re.I))
    return dict(rate=rate, y=y, u=u, v=v, et=et, dt=dt, md5=same and not hash_err)


# ---- BD-rate (piecewise cubic Hermite, Fritsch-Carlson / pchip, as in JVET CTC tools) ----
def _pchip_slopes(x, y):
    n = len(x)
    h = [x[i + 1] - x[i] for i in range(n - 1)]
    dl = [(y[i + 1] - y[i]) / h[i] for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if dl[i - 1] * dl[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / dl[i - 1] + w2 / dl[i])
    def end(h0, h1, d0, d1):
        s = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if s * d0 <= 0:
            return 0.0
        if d0 * d1 <= 0 and abs(s) > abs(3 * d0):
            return 3 * d0
        return s
    m[0] = end(h[0], h[1], dl[0], dl[1])
    m[-1] = end(h[-1], h[-2], dl[-1], dl[-2])
    return m


def _pchip_integral(x, y, a, b):
    order = sorted(range(len(x)), key=lambda i: x[i])
    x = [x[i] for i in order]; y = [y[i] for i in order]
    m = _pchip_slopes(x, y)
    total = 0.0
    for i in range(len(x) - 1):
        lo, hi = max(a, x[i]), min(b, x[i + 1])
        if hi <= lo:
            continue
        h = x[i + 1] - x[i]
        # exact integral of cubic Hermite over [lo, hi] via Simpson on sub-steps (cubic -> exact)
        def f(t):
            s = (t - x[i]) / h
            h00, h10 = 2*s**3 - 3*s**2 + 1, s**3 - 2*s**2 + s
            h01, h11 = -2*s**3 + 3*s**2, s**3 - s**2
            return h00*y[i] + h10*h*m[i] + h01*y[i+1] + h11*h*m[i+1]
        total += (hi - lo) / 6 * (f(lo) + 4 * f((lo + hi) / 2) + f(hi))
    return total


def bd_rate(r1, p1, r2, p2):
    import math
    l1 = [math.log10(r) for r in r1]; l2 = [math.log10(r) for r in r2]
    lo, hi = max(min(p1), min(p2)), min(max(p1), max(p2))
    i1 = _pchip_integral(p1, l1, lo, hi); i2 = _pchip_integral(p2, l2, lo, hi)
    return (10 ** ((i2 - i1) / (hi - lo)) - 1) * 100


def report():
    res = {b: {q: parse(b, q) for q in QPS} for b in BUILDS}
    lines = [f"AI, BasketballPass 416x240, {FRAMES} frame(s), QP {QPS}", ""]
    lines.append("Per-point data")
    lines.append(f"{'build':6} {'QP':>3} {'kbps':>10} {'Y':>8} {'U':>8} {'V':>8} {'EncT':>9} {'DecT':>7} MD5")
    for b in BUILDS:
        for q in QPS:
            r = res[b][q]
            lines.append(f"{b:6} {q:>3} {r['rate']:>10.4f} {r['y']:>8.4f} {r['u']:>8.4f} {r['v']:>8.4f} "
                         f"{r['et']:>9.3f} {r['dt']:>7.3f} {'OK' if r['md5'] else 'MISMATCH'}")
    lines += ["", "BD-rate vs anchor (negative = gain); time ratios = geometric mean over QPs",
              f"{'build':6} {'Y':>8} {'U':>8} {'V':>8} {'EncT':>7} {'DecT':>7} {'MD5':>6}"]
    a = res["anchor"]
    ar = [a[q]["rate"] for q in QPS]
    for b in BUILDS[1:]:
        t = res[b]; tr = [t[q]["rate"] for q in QPS]
        bd = [bd_rate(ar, [a[q][c] for q in QPS], tr, [t[q][c] for q in QPS]) for c in "yuv"]
        gm = lambda k: (lambda xs: __import__("math").prod(xs) ** (1 / len(xs)))([t[q][k] / a[q][k] for q in QPS])
        ok = all(t[q]["md5"] for q in QPS)
        lines.append(f"{b:6} {bd[0]:>7.2f}% {bd[1]:>7.2f}% {bd[2]:>7.2f}% {gm('et')*100:>6.1f}% {gm('dt')*100:>6.1f}% "
                     f"{'OK' if ok else 'FAIL':>6}")
    lines.append(f"anchor MD5: {'OK' if all(a[q]['md5'] for q in QPS) else 'FAIL'}")
    txt = "\n".join(lines)
    open(os.path.join(OUT, "summary.txt"), "w").write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        report(); sys.exit()
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    # QP-major order so every build at a given QP runs under the same load
    jobs = [(b, q) for q in QPS for b in BUILDS]
    with ThreadPoolExecutor(workers) as ex:
        errs = [r for r in ex.map(lambda j: run_one(*j), jobs) if r[2]]
    for e in errs:
        print("FAILED", e)
    if not errs:
        report()
