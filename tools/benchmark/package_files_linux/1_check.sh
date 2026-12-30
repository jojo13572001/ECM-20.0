#!/usr/bin/env bash
source "$(dirname "$0")/_common.sh"
echo "=== 檢查執行檔、cfg 和 YUV（依 settings.sh 的設定）==="
"$PY" bench/ecm_bench.py check "${ARGS[@]}" "$@"
