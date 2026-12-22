@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    where python >nul 2>nul
    if %errorlevel%==0 (
        set "PY=python"
    ) else (
        echo Python 3 is required but was not found on PATH.
        echo Install it from https://www.python.org/downloads/ and check "Add python.exe to PATH".
        pause
        exit /b 1
    )
)

%PY% -m bridge.main %*
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%
