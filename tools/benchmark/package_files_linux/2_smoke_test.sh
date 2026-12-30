#!/usr/bin/env bash
source "$(dirname "$0")/_common.sh"
echo "=== 冒煙測試：BasketballPass、AI、只編 1 幀，anchor/B/C/D 各 4 個 QP，約 10-20 分鐘 ==="
"$PY" bench/ecm_bench.py all --config bench.json --cfgs AI --seqs BasketballPass --frames 1 --tag smoke "$@"
