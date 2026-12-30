@echo off
chcp 65001 >nul
set PY=
py -3 --version >nul 2>nul && set PY=py -3
if not defined PY python --version >nul 2>nul && set PY=python
if not defined PY (
  echo [錯誤] 找不到 Python 3。請到 https://www.python.org/downloads/windows/ 安裝，安裝時勾選 "Add python.exe to PATH"。
  pause
  exit /b 1
)
%PY% "%~dp0tool\ecm_bench.py" build --config "%~dp0bench.json" %*
pause
