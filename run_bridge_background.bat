@echo off
setlocal
cd /d "%~dp0"

where pyw >nul 2>nul
if %errorlevel%==0 (
    set "PYW=pyw -3"
) else (
    where pythonw >nul 2>nul
    if %errorlevel%==0 (
        set "PYW=pythonw"
    ) else (
        echo pythonw.exe not found. Install Python 3 or use run_bridge.bat.
        pause
        exit /b 1
    )
)

echo Starting Live Traffic bridge in background...
echo Logs: %CD%\bridge.log
start "" /B %PYW% -m bridge.main %* > bridge.log 2>&1
echo Started. To stop it, end "pythonw.exe" in Task Manager.
