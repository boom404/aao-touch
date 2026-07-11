@echo off
REM ---------------------------------------------------------------------------
REM  aao-touch launcher (FastAPI + Uvicorn).
REM
REM  - Runs from this folder so config/ and static/ resolve correctly.
REM  - Creates the .venv virtual environment and installs requirements the first
REM    time only (when the venv does not yet exist).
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
    call "%VENV%\Scripts\activate.bat"
    echo Installing requirements...
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo pip install failed - see the output above.
        pause
        exit /b 1
    )
) else (
    call "%VENV%\Scripts\activate.bat"
)

echo.
echo Starting aao-touch. Open http://localhost:8000 on this PC or http://^<local-ip^>:8000 on a tablet.
echo Press Ctrl+C to stop.
echo.
python -m src.app
if errorlevel 1 pause

endlocal
