# shared setup, sourced by the other scripts
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
PY=$(command -v python3 || true)
if [ -z "$PY" ]; then
  echo "[錯誤] 找不到 python3。Ubuntu/Debian: sudo apt install python3 ；RHEL/Rocky: sudo dnf install python3"
  exit 1
fi
source ./settings.sh
ARGS=(--config bench.json --cfgs "$CFGS" --tag "$TAG")
if [ -n "$CLASSES" ]; then ARGS+=(--classes "$CLASSES"); fi
if [ -n "$FRAMES" ]; then ARGS+=(--frames "$FRAMES"); fi
