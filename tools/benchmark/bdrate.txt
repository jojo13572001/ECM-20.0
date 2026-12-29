#!/usr/bin/env python3
"""BD-rate (Bjontegaard delta rate) for JVET-style RD data.

Default method is piecewise cubic Hermite interpolation (PCHIP, Fritsch-Carlson
slopes, same as scipy.interpolate.PchipInterpolator) of log10(bitrate) as a
function of PSNR, integrated over the overlapping PSNR range.  JVET CTC asks for
piecewise cubic interpolation (the JVET Excel template); this code is an
independent re-implementation, so expect differences in the order of 0.01 %
against the official template.  For a contribution, paste the numbers into the
official JVET template (ecm_bench.py writes paste-ready TSV files).

method="poly" gives the classic VCEG-M33 cubic polynomial fit.

No third-party packages needed.

Usage as a library:
    from bdrate import bd_rate
    bd_rate([r1,r2,r3,r4], [p1,p2,p3,p4], [r1t,...], [p1t,...])   # -> percent

Usage from the command line (CSV with columns: rate_a,psnr_a,rate_t,psnr_t, one row per QP):
    python bdrate.py points.csv
"""
import math
import sys


def _sign(v):
    return (v > 0) - (v < 0)


def _pchip_slopes(x, y):
    n = len(x)
    h = [x[i + 1] - x[i] for i in range(n - 1)]
    d = [(y[i + 1] - y[i]) / h[i] for i in range(n - 1)]
    m = [0.0] * n
    if n == 2:
        m[0] = m[1] = d[0]
        return m
    for k in range(1, n - 1):
        if d[k - 1] * d[k] <= 0:
            m[k] = 0.0
        else:
            w1 = 2 * h[k] + h[k - 1]
            w2 = h[k] + 2 * h[k - 1]
            m[k] = (w1 + w2) / (w1 / d[k - 1] + w2 / d[k])

    def edge(h0, h1, d0, d1):
        s = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if _sign(s) != _sign(d0):
            s = 0.0
        elif _sign(d0) != _sign(d1) and abs(s) > abs(3 * d0):
            s = 3 * d0
        return s

    m[0] = edge(h[0], h[1], d[0], d[1])
    m[-1] = edge(h[-1], h[-2], d[-1], d[-2])
    return m


def _hermite(x, y, m, i, t):
    h = x[i + 1] - x[i]
    s = (t - x[i]) / h
    h00 = 2 * s ** 3 - 3 * s ** 2 + 1
    h10 = s ** 3 - 2 * s ** 2 + s
    h01 = -2 * s ** 3 + 3 * s ** 2
    h11 = s ** 3 - s ** 2
    return h00 * y[i] + h10 * h * m[i] + h01 * y[i + 1] + h11 * h * m[i + 1]


def _pchip_integral(x, y, lo, hi):
    """Exact integral of the PCHIP interpolant on [lo, hi] (Simpson is exact for cubics)."""
    m = _pchip_slopes(x, y)
    total = 0.0
    for i in range(len(x) - 1):
        a = max(lo, x[i])
        b = min(hi, x[i + 1])
        if b <= a:
            continue
        mid = 0.5 * (a + b)
        total += (b - a) / 6.0 * (_hermite(x, y, m, i, a) + 4 * _hermite(x, y, m, i, mid) + _hermite(x, y, m, i, b))
    return total


def _polyfit3(x, y):
    """Least-squares cubic fit, returns coefficients c0..c3 (c0 + c1 x + c2 x^2 + c3 x^3)."""
    n = 4
    A = [[sum(xi ** (r + c) for xi in x) for c in range(n)] for r in range(n)]
    B = [sum(yi * xi ** r for xi, yi in zip(x, y)) for r in range(n)]
    # Gaussian elimination
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(A[r][col]))
        A[col], A[piv] = A[piv], A[col]
        B[col], B[piv] = B[piv], B[col]
        for r in range(col + 1, n):
            f = A[r][col] / A[col][col]
            for c in range(col, n):
                A[r][c] -= f * A[col][c]
            B[r] -= f * B[col]
    c = [0.0] * n
    for r in range(n - 1, -1, -1):
        c[r] = (B[r] - sum(A[r][k] * c[k] for k in range(r + 1, n))) / A[r][r]
    return c


def _poly_integral(c, lo, hi):
    F = lambda t: sum(c[k] * t ** (k + 1) / (k + 1) for k in range(4))
    return F(hi) - F(lo)


def _prepare(rates, psnrs):
    pts = sorted(zip(psnrs, rates))
    x = [p for p, _ in pts]
    y = [math.log10(r) for _, r in pts]
    for i in range(len(x) - 1):
        if x[i + 1] <= x[i]:
            raise ValueError("PSNR values must be strictly increasing with rate: %s" % psnrs)
    return x, y


def bd_rate(rate_a, psnr_a, rate_t, psnr_t, method="pchip"):
    """BD-rate of test vs anchor in percent (negative = bit saving)."""
    if len(rate_a) < 2 or len(rate_t) < 2 or len(rate_a) != len(psnr_a) or len(rate_t) != len(psnr_t):
        raise ValueError("need matching lists with at least 2 points")
    if min(rate_a + rate_t) <= 0:
        raise ValueError("rates must be > 0")
    xa, ya = _prepare(rate_a, psnr_a)
    xt, yt = _prepare(rate_t, psnr_t)
    lo = max(xa[0], xt[0])
    hi = min(xa[-1], xt[-1])
    if hi <= lo:
        raise ValueError("RD curves do not overlap in PSNR")
    if method == "pchip":
        ia = _pchip_integral(xa, ya, lo, hi)
        it = _pchip_integral(xt, yt, lo, hi)
    elif method == "poly":
        ia = _poly_integral(_polyfit3(xa, ya), lo, hi)
        it = _poly_integral(_polyfit3(xt, yt), lo, hi)
    else:
        raise ValueError("method must be pchip or poly")
    avg = (it - ia) / (hi - lo)
    return (10 ** avg - 1) * 100.0


def _main(argv):
    import csv
    if len(argv) < 2:
        print(__doc__)
        return 1
    ra, pa, rt, pt = [], [], [], []
    with open(argv[1], newline="") as fp:
        for row in csv.DictReader(fp):
            ra.append(float(row["rate_a"])); pa.append(float(row["psnr_a"]))
            rt.append(float(row["rate_t"])); pt.append(float(row["psnr_t"]))
    print("BD-rate (pchip): %.2f %%" % bd_rate(ra, pa, rt, pt))
    print("BD-rate (poly) : %.2f %%" % bd_rate(ra, pa, rt, pt, "poly"))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
