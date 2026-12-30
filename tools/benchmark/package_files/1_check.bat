@echo off
call "%~dp0_common.bat" || exit /b 1
echo === 檢查執行檔、cfg 和 YUV（依 settings.bat 的設定）===
%PY% "%~dp0bench\ecm_bench.py" check %ARGS%
pause
