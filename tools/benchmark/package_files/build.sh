#!/usr/bin/env bash
# Build every entry of bench.json that has "src" into bins/<name>/ (up-to-date ones are skipped).
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null || { echo "[錯誤] 找不到 python3（sudo apt install python3）"; exit 1; }
exec python3 tool/ecm_bench.py build --config bench.json "$@"
