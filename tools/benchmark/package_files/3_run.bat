@echo off
call "%~dp0_common.bat" || exit /b 1
echo === 正式執行：%ARGS% ===
echo 中斷後重新執行這個檔即可續跑，已完成的會跳過。
%PY% "%~dp0bench\ecm_bench.py" all %ARGS% %*
pause
