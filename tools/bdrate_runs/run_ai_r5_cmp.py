"""Round 5: decode anchor bitstreams with bins/r5_cmp (DIMD_VAR_COMPARE): stock drives decoding, every single-line luma DIMD
call also runs B1/C1/D1 on the same samples and counts how often their DIMD output differs. Usage: python run_ai_r5_cmp.py"""
import os, subprocess
import run_ai as r1
HERE = os.path.dirname(os.path.abspath(__file__))
DEC = os.path.join(r1.ECM, "bins", "r5_cmp", "DecoderApp.exe")
OUT = os.path.join(HERE, "ai_r5_cmp")
for src in ("ai_2f", "ai_1f"):
    for q in r1.QPS:
        a = os.path.join(HERE, src, "anchor", f"QP{q}"); d = os.path.join(OUT, src, f"QP{q}"); os.makedirs(d, exist_ok=True)
        rec = os.path.join(d, "dec_rec.yuv")
        log = subprocess.run([DEC, "-b", os.path.join(a, "str.bin"), "-o", rec], capture_output=True, text=True, check=True).stdout
        open(os.path.join(d, "dec.log"), "w").write(log)
        same = r1.md5(rec) == r1.md5(os.path.join(a, "dec_rec.yuv")); os.remove(rec)
        print(f"== {src} QP{q} output == anchor: {same}")
        for l in log.splitlines():
            if "var compare" in l or "counter]" in l: print(l)
