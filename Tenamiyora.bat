@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  set "PY=python"
) else (
  set "PY=py -3"
)
%PY% -c "import sys; assert sys.version_info >= (3,10)" || goto :fail
node build.mjs || goto :fail
%PY% -u server.py
if errorlevel 1 goto :fail
exit /b 0
:fail
echo Tenamiyora startup failed. Python 3.10+ and Node.js 24+ are required.
pause
exit /b 1
