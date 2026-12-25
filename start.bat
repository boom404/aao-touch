@echo off
REM ---------------------------------------------------------------------------
REM  aao-touch launcher (FastAPI + Uvicorn).
REM
REM  - Runs from this folder so config/ and static/ resolve correctly.
REM  - Creates the .venv virtual environment if it does not exist yet.
REM  - Installs the requirements when they have not been installed completely yet or
REM    when requirements.txt has changed (compared with a copy kept in .venv).
REM  - Activates the venv and starts the server on the host/port from
REM    config\settings.json. The window stays open on error.
REM ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"

set "VENV=.venv"
set "PYLAUNCH=py -3"

if not exist "%VENV%\Scripts\python.exe" (
    echo Creating virtual environment with 64-bit Python 3.12+...
    %PYLAUNCH% -m venv "%VENV%"
    if errorlevel 1 (
        echo.
        echo Failed to create the venv. Is 64-bit Python 3.12+ installed? Check with: py -0p
        pause
        exit /b 1
    )
)
call "%VENV%\Scripts\activate.bat"

fc /b requirements.txt "%VENV%\requirements.installed" >nul 2>&1
if not errorlevel 1 goto start

echo Installing requirements...
python -m pip install -r requirements.txt
if not errorlevel 1 (
    copy /y requirements.txt "%VENV%\requirements.installed" >nul
    goto start
)
echo.
python -c "import fastapi, uvicorn, httpx, pydantic" >nul 2>&1
if errorlevel 1 (
    echo pip install failed - see the output above. If it keeps failing, delete the
    echo %VENV% folder and start again.
    pause
    exit /b 1
)
echo pip install failed ^(offline?^) - starting with the packages already installed.

:start
echo.
echo Starting AAO-Touch. Open http://localhost:8000 on this PC or http://^<local-ip^>:8000 on a tablet.
echo Press Ctrl+C to stop.
echo.
python -m src.app
if errorlevel 1 pause

endlocal
