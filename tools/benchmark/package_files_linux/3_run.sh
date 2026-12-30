#!/usr/bin/env bash
# Runs in the background (keeps going after you log out); progress goes to results/<TAG>.log.
# Run it again after an interruption: finished jobs are skipped.   Foreground: FG=1 ./3_run.sh
source "$(dirname "$0")/_common.sh"
mkdir -p results
LOG="results/$TAG.log"
if [ "${FG:-0}" = "1" ]; then
  "$PY" bench/ecm_bench.py all "${ARGS[@]}" "$@" 2>&1 | tee -a "$LOG"
  exit
fi
setsid nohup "$PY" -u bench/ecm_bench.py all "${ARGS[@]}" "$@" >>"$LOG" 2>&1 &
echo "$!" > "results/$TAG.pid"
echo "已在背景執行（PID $!）：${ARGS[*]} $*"
echo "看進度：tail -f $LOG        停止（連同正在跑的編碼）：kill -- -\$(cat results/$TAG.pid)"
