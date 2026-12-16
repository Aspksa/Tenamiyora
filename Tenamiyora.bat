@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || goto :directory_failed
set "PY="
echo [Tenamiyora] Searching for a working Python 3.10+...
call :try_python "%CD%\runtime\python\python.exe"
if defined PY goto :python_ready
call :try_python "%CD%\.venv\Scripts\python.exe"
if defined PY goto :python_ready
call :try_python python.exe
if defined PY goto :python_ready
call :try_python python3.exe
if defined PY goto :python_ready
for %%V in (314 313 312 311 310) do (
    call :try_python "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
    if defined PY goto :python_ready
    call :try_python "%ProgramFiles%\Python%%V\python.exe"
    if defined PY goto :python_ready
)
for %%V in (3.14 3.13 3.12 3.11 3.10) do (
    call :try_python py.exe -%%V
    if defined PY goto :python_ready
)
call :try_python py.exe -3
if defined PY goto :python_ready
echo [ERROR] No working Python 3.10+ found. Install or repair Python from python.org.
goto :fail

:python_ready
echo [OK] Python:
%PY% -c "import sys; print(sys.executable); print(sys.version.split()[0])"
echo [Tenamiyora] Checking Node.js 24+...
node.exe -e "process.exit(Number(process.versions.node.split(String.fromCharCode(46))[0]) >= 24 ? 0 : 1)" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js 24+ is missing or cannot start. Install Node.js from nodejs.org.
    goto :fail
)
node.exe --version
node.exe build.mjs
if errorlevel 1 (
    echo [ERROR] TypeScript build failed.
    goto :fail
)
%PY% -u server.py
if errorlevel 1 (
    echo [ERROR] Python server failed. See the error above.
    goto :fail
)
popd
exit /b 0

:try_python
if defined PY exit /b 0
%* -c "import sys,sqlite3; sys.exit(0 if sys.version_info[:2] >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY=%*"
exit /b 0

:fail
popd
pause
exit /b 1

:directory_failed
echo [ERROR] Cannot open the project directory.
pause
exit /b 1
