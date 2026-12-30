@echo off
call "%~dp0_common.bat" || exit /b 1
%PY% "%~dp0bench\ecm_bench.py" report %ARGS% %*
echo.
echo 完整表格：results\%TAG%\report\summary.md
pause
