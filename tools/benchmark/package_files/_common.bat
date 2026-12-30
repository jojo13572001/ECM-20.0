@rem shared setup: UTF-8 console, package folder, find Python
chcp 65001 >nul
cd /d "%~dp0"
set PY=
py -3 --version >nul 2>nul && set PY=py -3
if not defined PY python --version >nul 2>nul && set PY=python
if not defined PY (
  echo [錯誤] 找不到 Python 3。請到 https://www.python.org/downloads/windows/ 安裝，安裝時勾選 "Add python.exe to PATH"。
  pause
  exit /b 1
)
call "%~dp0settings.bat"
set ARGS=--config "%~dp0bench.json" --cfgs %CFGS% --tag %TAG%
if not "%CLASSES%"=="" set ARGS=%ARGS% --classes %CLASSES%
if not "%FRAMES%"=="" set ARGS=%ARGS% --frames %FRAMES%
exit /b 0
