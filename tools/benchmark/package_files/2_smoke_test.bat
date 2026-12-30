@echo off
call "%~dp0_common.bat" || exit /b 1
echo === 冒煙測試：BasketballPass、AI、只編 1 幀，anchor/B/C/D 各 4 個 QP，約 10-20 分鐘 ===
%PY% "%~dp0bench\ecm_bench.py" all --config "%~dp0bench.json" --cfgs AI --seqs BasketballPass --frames 1 --tag smoke %*
pause
