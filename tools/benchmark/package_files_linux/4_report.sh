#!/usr/bin/env bash
source "$(dirname "$0")/_common.sh"
"$PY" bench/ecm_bench.py report "${ARGS[@]}" "$@"
echo
echo "完整表格：results/$TAG/report/summary.md"
