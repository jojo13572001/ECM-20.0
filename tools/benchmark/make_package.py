#!/usr/bin/env python3
"""Build a self-contained benchmark package to copy to another machine.

  python make_package.py --out C:/path/ECM_bench_pkg --zip            (Windows: ready-built exe)
  python make_package.py --out C:/path/ECM_bench_linux --linux --zip  (Linux: source + 0_build.sh, .tar.gz)

Linux package: ecm_src/ (git archive of the committed HEAD), bench/, package_files_linux/*;
the executables are built on the target with 0_build.sh.

Collects, from this ECM checkout:
  bins/<name>/EncoderApp.exe, DecoderApp.exe   (+ the VC++ runtime DLLs, so nothing needs installing)
  cfg/                                          (the ECM cfg folder)
  bench/                                        (ecm_bench.py, bdrate.py, sequence list)
  bench.json, *.bat, README.md, VERSION.txt     (from package_files/)

By default the executables come from build_<name>/exe/ for anchor, B, C, D
(override with --bin NAME=FOLDER, repeatable). Only the Python standard library is used.
"""
import argparse
import datetime
import os
import shutil
import subprocess
import io
import sys
import tarfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ECM = os.path.normpath(os.path.join(HERE, "..", ".."))
DEFAULT_BUILDS = ["anchor", "B", "C", "D"]
RUNTIME_DLLS = ["msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"]
BENCH_FILES = ["ecm_bench.py", "bdrate.py", "ecm20_ctc_sequences.csv", "ECM20_CTC_sequences.md"]


def git(*a):
    try:
        return subprocess.run(["git", "-C", ECM] + list(a), stdout=subprocess.PIPE, check=True).stdout.decode().strip()
    except Exception:  # noqa: BLE001
        return "?"


def write_version(out, builds):
    with open(os.path.join(out, "VERSION.txt"), "w", encoding="utf-8", newline="\n") as fp:
        fp.write("package built %s\n" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
        fp.write("ECM source: branch %s, commit %s%s\n" % (git("rev-parse", "--abbrev-ref", "HEAD"), git("rev-parse", "HEAD"),
                                                         " (uncommitted changes in source/ are NOT in this package)"
                                                         if git("status", "--porcelain", "--", "source") else ""))
        fp.write("builds: %s\n" % ", ".join(builds))
        fp.write("defines: anchor = none; B = DIMD_EXP_B_SINGLE_STEP2=1; C = DIMD_EXP_C_SINGLE_2X2=1; "
                 "D = DIMD_EXP_D_SINGLE_2X2_STEP2=1 (see tools/BUILD_VARIANTS.md)\n")


def make_linux(args):
    out = os.path.abspath(args.out)
    if os.path.exists(out):
        if not args.force:
            sys.exit("%s exists (use --force to replace it)" % out)
        shutil.rmtree(out)
    os.makedirs(out)
    # committed source only, LF line endings, so the build is exactly the commit in VERSION.txt
    tar = subprocess.run(["git", "-C", ECM, "-c", "core.autocrlf=false", "archive", "--format=tar", "HEAD"],
                         stdout=subprocess.PIPE, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        tf.extractall(os.path.join(out, "ecm_src"))
    os.makedirs(os.path.join(out, "bench"))
    for f in BENCH_FILES:
        shutil.copy2(os.path.join(HERE, f), os.path.join(out, "bench"))
    pkg = os.path.join(HERE, "package_files_linux")
    for f in os.listdir(pkg):
        data = open(os.path.join(pkg, f), "rb").read()
        if f.endswith((".sh", ".md", ".json")):
            data = data.replace(b"\r\n", b"\n")
        with open(os.path.join(out, f), "wb") as fp:
            fp.write(data)
    for f in BENCH_FILES:
        p = os.path.join(out, "bench", f)
        with open(p, "rb") as fp:
            data = fp.read()
        with open(p, "wb") as fp:
            fp.write(data.replace(b"\r\n", b"\n"))
    os.makedirs(os.path.join(out, "yuv"))
    write_version(out, DEFAULT_BUILDS)
    if args.zip:
        z = out.rstrip("\\/") + ".tar.gz"
        top = os.path.basename(out)

        def fix(ti):
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            if ti.isdir() or ti.name.endswith(".sh") or ti.name.endswith("ecm_bench.py"):
                ti.mode = 0o755
            else:
                ti.mode = 0o644
            return ti
        with tarfile.open(z, "w:gz") as tf:
            tf.add(out, arcname=top, filter=fix)
        print("tar.gz: %s (%.0f MB)" % (z, os.path.getsize(z) / 1e6))
    print("package: %s" % out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="package folder to create (must not exist, or use --force)")
    ap.add_argument("--bin", action="append", default=[], help="NAME=FOLDER with EncoderApp.exe/DecoderApp.exe")
    ap.add_argument("--zip", action="store_true", help="also write <out>.zip (with --linux: <out>.tar.gz)")
    ap.add_argument("--linux", action="store_true", help="Linux package: source code + build script, no exe")
    ap.add_argument("--force", action="store_true", help="replace --out if it exists")
    args = ap.parse_args()

    if args.linux:
        return make_linux(args)
    bins = {b: os.path.join(ECM, "build_" + b, "exe") for b in DEFAULT_BUILDS}
    if args.bin:
        bins = {}
        for item in args.bin:
            name, _, folder = item.partition("=")
            bins[name] = folder
    for name, folder in bins.items():
        for exe in ("EncoderApp.exe", "DecoderApp.exe"):
            if not os.path.isfile(os.path.join(folder, exe)):
                sys.exit("missing %s for %s in %s" % (exe, name, folder))

    out = os.path.abspath(args.out)
    if os.path.exists(out):
        if not args.force:
            sys.exit("%s exists (use --force to replace it)" % out)
        shutil.rmtree(out)
    os.makedirs(out)

    sysdir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    for name, folder in bins.items():
        dst = os.path.join(out, "bins", name)
        os.makedirs(dst)
        for exe in ("EncoderApp.exe", "DecoderApp.exe"):
            shutil.copy2(os.path.join(folder, exe), dst)
        for dll in RUNTIME_DLLS:
            src = os.path.join(sysdir, dll)
            if os.path.isfile(src):
                shutil.copy2(src, dst)
            else:
                print("warning: %s not found; the target machine then needs vc_redist.x64.exe" % src)

    shutil.copytree(os.path.join(ECM, "cfg"), os.path.join(out, "cfg"))
    os.makedirs(os.path.join(out, "bench"))
    for f in BENCH_FILES:
        shutil.copy2(os.path.join(HERE, f), os.path.join(out, "bench"))
    pkg = os.path.join(HERE, "package_files")
    for f in os.listdir(pkg):
        shutil.copy2(os.path.join(pkg, f), out)
    os.makedirs(os.path.join(out, "yuv"))

    write_version(out, bins)

    if args.zip:
        z = out.rstrip("\\/") + ".zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            for dp, _, files in os.walk(out):
                for f in files:
                    p = os.path.join(dp, f)
                    zf.write(p, os.path.join(os.path.basename(out), os.path.relpath(p, out)))
            zf.writestr(os.path.basename(out) + "/yuv/", "")
        print("zip: %s (%.0f MB)" % (z, os.path.getsize(z) / 1e6))
    print("package: %s" % out)


if __name__ == "__main__":
    main()
