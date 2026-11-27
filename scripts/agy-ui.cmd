@echo off
setlocal enabledelayedexpansion

REM Antigravity UI managed launcher for Windows (Google Antigravity Plugin)
REM Discovers Python 3.11-3.14 and dispatches to scripts\runtime.py.

set "LAUNCHER_DIR=%~dp0"
set "RUNTIME=%LAUNCHER_DIR%runtime.py"
set "PROBE=import sys; raise SystemExit(0 if (3, 11) <= sys.version_info[:2] <= (3, 14) else 1)"

if defined AGY_UI_PYTHON (
    "%AGY_UI_PYTHON%" -c "%PROBE%" >nul 2>&1
    if !ERRORLEVEL! EQU 0 (
        "%AGY_UI_PYTHON%" "%RUNTIME%" %*
        exit /b !ERRORLEVEL!
    )
    echo x AGY_UI_PYTHON (%AGY_UI_PYTHON%) is not a valid Python 3.11-3.14 interpreter. 1>&2
    exit /b 1
)

for %%P in ("py -3" "py -3.14" "py -3.13" "py -3.12" "py -3.11" "python3" "python") do (
    %%~P -c "%PROBE%" >nul 2>&1
    if !ERRORLEVEL! EQU 0 (
        %%~P "%RUNTIME%" %*
        exit /b !ERRORLEVEL!
    )
)

echo x Antigravity UI requires Python 3.11 to 3.14 on PATH (or set AGY_UI_PYTHON). 1>&2
exit /b 1
