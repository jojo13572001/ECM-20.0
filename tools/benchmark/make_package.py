#!/usr/bin/env python3
"""Build the benchmark package to copy to a workstation (same layout for Windows and Linux).

  python make_package.py --out C:/path/ECM_bench

writes <out>/ and two archives next to it:
  <out>_windows.zip     includes ready-built bins/ for Windows (build.bat then skips them)
  <out>_linux.tar.gz    no executables; build.sh compiles them on the workstation

Layout:
  build.bat / build.sh   step 1: build every entry of bench.json that has "src" into bins/<name>/
  bench.bat / bench.sh   step 2: check + run + report
  bench.json             the experiment: builds (source folder + defines) and what to run
  src/ECM/               git archive of the committed HEAD of this ECM checkout
  tool/                  ecm_bench.py, bdrate.py, sequence list
  bins/                  (Windows archive only) the builds, with BUILD_INFO.json
  yuv/  results/         sequences / outputs

The Windows bins come from bins/<name> of a previous `build` in --bins-from (default: the package's own
build of this checkout, see --build-here). Only the Python standard library is used.
"""
import argparse
import datetime
import io
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ECM = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL_FILES = ["ecm_bench.py", "bdrate.py", "ecm20_ctc_sequences.csv", "ECM20_CTC_sequences.md"]


def git(*a):
    try:
        return subprocess.run(["git", "-C", ECM] + list(a), stdout=subprocess.PIPE, check=True).stdout.decode().strip()
    except Exception:  # noqa: BLE001
        return "?"


def write_lf(path, data):
    with open(path, "wb") as fp:
        fp.write(data.replace(b"\r\n", b"\n"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="package folder to create")
    ap.add_argument("--bins-from", help="folder whose bins/<name>/ (with BUILD_INFO.json) go into the Windows zip")
    ap.add_argument("--force", action="store_true", help="replace --out if it exists")
    args = ap.parse_args()
    if git("status", "--porcelain", "--", "source"):
        print("warning: source/ has uncommitted changes; the package gets the committed HEAD only")

    out = os.path.abspath(args.out)
    if os.path.exists(out):
        if not args.force:
            sys.exit("%s exists (use --force to replace it)" % out)
        shutil.rmtree(out)
    os.makedirs(out)

    # source: committed HEAD, LF line endings
    tar = subprocess.run(["git", "-C", ECM, "-c", "core.autocrlf=false", "archive", "--format=tar", "HEAD"],
                         stdout=subprocess.PIPE, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        tf.extractall(os.path.join(out, "src", "ECM"))
    os.makedirs(os.path.join(out, "tool"))
    for f in TOOL_FILES:
        with open(os.path.join(HERE, f), "rb") as fp:
            write_lf(os.path.join(out, "tool", f), fp.read())
    pkg = os.path.join(HERE, "package_files")
    for f in os.listdir(pkg):
        with open(os.path.join(pkg, f), "rb") as fp:
            data = fp.read()
        if f.endswith(".bat"):
            with open(os.path.join(out, f), "wb") as o:
                o.write(data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        else:
            write_lf(os.path.join(out, f), data)
    for d in ("yuv", "results"):
        os.makedirs(os.path.join(out, d))
    with open(os.path.join(out, "VERSION.txt"), "w", encoding="utf-8", newline="\n") as fp:
        fp.write("package built %s\n" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
        fp.write("src/ECM: branch %s, commit %s\n" % (git("rev-parse", "--abbrev-ref", "HEAD"), git("rev-parse", "HEAD")))

    top = os.path.basename(out)

    # Linux archive: no executables, executable bits on scripts
    def fix(ti):
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = ""
        ti.mode = 0o755 if (ti.isdir() or ti.name.endswith(".sh")) else 0o644
        return ti
    tgz = out + "_linux.tar.gz"
    with tarfile.open(tgz, "w:gz") as tf:
        for f in sorted(os.listdir(out)):
            if not f.endswith(".bat"):
                tf.add(os.path.join(out, f), arcname=top + "/" + f, filter=fix)
    print("linux  : %s (%.0f MB)" % (tgz, os.path.getsize(tgz) / 1e6))

    # Windows archive: + ready-built bins
    bins_src = os.path.join(os.path.abspath(args.bins_from), "bins") if args.bins_from else None
    if bins_src and os.path.isdir(bins_src):
        shutil.copytree(bins_src, os.path.join(out, "bins"))
    else:
        print("note: no --bins-from, the Windows zip has no executables (build.bat will compile them)")
    z = out + "_windows.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for dp, dns, fns in os.walk(out):
            dns.sort()
            rel = os.path.relpath(dp, out)
            if not fns and not dns:
                zf.writestr(top + "/" + rel.replace("\\", "/") + "/", "")
            for f in sorted(fns):
                if rel == "." and f.endswith(".sh"):
                    continue  # only the top-level launchers; src/ keeps its .sh (part of the build fingerprint)
                p = os.path.join(dp, f)
                zf.write(p, top + "/" + os.path.relpath(p, out).replace("\\", "/"))
    print("windows: %s (%.0f MB)" % (z, os.path.getsize(z) / 1e6))
    print("folder : %s" % out)


if __name__ == "__main__":
    main()
