@echo off
setlocal
cd /d "%~dp0"

if not exist "%~dp0LiveTrafficBridge.exe" (
    echo ERROR: LiveTrafficBridge.exe was not found next to this file.
    echo Unzip the whole Windows package into one folder first.
    pause
    exit /b 1
)

set "FGFS="
for %%P in ("%PROGRAMFILES%" "%PROGRAMFILES(X86)%" "%LOCALAPPDATA%") do (
    for /d %%D in ("%%~P\FlightGear*") do (
        if exist "%%~D\bin\fgfs.exe" set "FGFS=%%~D\bin\fgfs.exe"
    )
)
if not defined FGFS (
    for /f "delims=" %%F in ('where fgfs.exe 2^>nul') do if not defined FGFS set "FGFS=%%F"
)
if not defined FGFS (
    echo ERROR: FlightGear (fgfs.exe) was not found.
    echo Install FlightGear 2024.1 or add its bin folder to PATH.
    pause
    exit /b 1
)

echo Starting FlightGear Live Traffic bridge...
start "" /min "%~dp0LiveTrafficBridge.exe"

echo Starting FlightGear: "%FGFS%"
"%FGFS%" --addon="%~dp0addon" --multiplay=in,10,127.0.0.1,5000 --telnet=socket,bi,60,127.0.0.1,5503,tcp %*
set "RC=%errorlevel%"

echo FlightGear closed. Stopping the bridge...
taskkill /F /IM LiveTrafficBridge.exe >nul 2>&1
exit /b %RC%
