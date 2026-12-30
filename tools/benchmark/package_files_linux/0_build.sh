#!/usr/bin/env bash
# Build the 4 ECM variants (anchor, B, C, D) from ecm_src/ into bins/<name>/.
# Needs: g++ (C++17, gcc 9 or newer), cmake 3.5+, make.   Takes about 10-20 minutes.
set -eu
cd "$(dirname "$0")"
JOBS=${JOBS:-$(nproc)}
for tool in cmake make g++; do
  command -v $tool >/dev/null || { echo "[錯誤] 找不到 $tool。Ubuntu/Debian: sudo apt install build-essential cmake ；RHEL/Rocky: sudo dnf install gcc-c++ make cmake"; exit 1; }
done
declare -A DEF=(
  [anchor]=""
  [B]="-DDIMD_EXP_B_SINGLE_STEP2=1"
  [C]="-DDIMD_EXP_C_SINGLE_2X2=1"
  [D]="-DDIMD_EXP_D_SINGLE_2X2_STEP2=1"
)
# one variant at a time: ECM writes its executables into ecm_src/bin, shared by all build folders
for v in anchor B C D; do
  echo "===== [$v] $(date +%T) defines: ${DEF[$v]:-(none)}"
  rm -rf ecm_src/bin
  cmake -S ecm_src -B "build/$v" -DCMAKE_BUILD_TYPE=Release "-DCMAKE_CXX_FLAGS=${DEF[$v]}" >"build_$v.log" 2>&1 \
    || { echo "cmake 設定失敗，見 build_$v.log"; exit 1; }
  cmake --build "build/$v" --target EncoderApp DecoderApp -- -j "$JOBS" >>"build_$v.log" 2>&1 \
    || { echo "編譯失敗，見 build_$v.log 最後幾行"; tail -20 "build_$v.log"; exit 1; }
  mkdir -p "bins/$v"
  for app in EncoderApp DecoderApp; do
    f=$(find ecm_src/bin -type f -name "$app" | head -1)
    [ -n "$f" ] || { echo "找不到編好的 $app"; exit 1; }
    cp "$f" "bins/$v/"
  done
  echo "===== [$v] $(date +%T) OK -> bins/$v/"
done
rm -f build_*.log
echo "全部編好了，接著執行 ./1_check.sh"
