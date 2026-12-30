#!/usr/bin/env bash
# check + run + report. Runs in the background (keeps going after logout); FG=1 ./bench.sh runs in the foreground.
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null || { echo "[錯誤] 找不到 python3（sudo apt install python3）"; exit 1; }
if [ "${FG:-0}" = "1" ]; then
  exec python3 tool/ecm_bench.py bench --config bench.json "$@"
fi
mkdir -p results
LOG="results/bench_$(date +%Y%m%d_%H%M%S).log"
setsid nohup python3 -u tool/ecm_bench.py bench --config bench.json "$@" >"$LOG" 2>&1 &
echo "$!" > results/bench.pid
echo "已在背景執行（PID $!），登出也會繼續。"
echo "看進度：tail -f $LOG"
echo "停止：  kill -- -\$(cat results/bench.pid)"
