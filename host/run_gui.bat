@echo off
rem ---------------------------------------------------------------------------
rem  Portable launcher for the Windows configuration GUI.
rem
rem  Keep this file ASCII-only: cmd.exe parses .bat files as ANSI/GBK, so UTF-8
rem  Chinese text inside a batch file gets mangled (that is the "window flashes
rem  and quits" bug this launcher exists to avoid).  The Chinese-named path is
rem  reached through launcher.py, which Python reads as UTF-8 correctly.
rem ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"

set "PYW="
where pyw     >nul 2>nul && set "PYW=pyw"
if not defined PYW ( where pythonw >nul 2>nul && set "PYW=pythonw" )
if not defined PYW ( where python  >nul 2>nul && set "PYW=python"  )

if not defined PYW (
    echo [ERROR] Python was not found on PATH.
    echo         Install Python 3.9+ from https://www.python.org/downloads/
    echo         and tick "Add python.exe to PATH" during setup, then run:
    echo             pip install -r requirements.txt
    pause
    exit /b 1
)

start "" %PYW% "%~dp0launcher.py"
exit /b 0
