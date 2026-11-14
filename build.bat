@echo off
setlocal
cd /d "%~dp0"
title Slipstack build

echo ============================================================
echo   Slipstack - one-click Windows build
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found.
    echo Install Python 3.10+ from https://www.python.org and tick
    echo "Add python.exe to PATH" during install, then re-run this.
    echo.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [1/3] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 goto :fail
)

echo [2/3] Installing dependencies (first run may take a while)...
call ".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :fail
call ".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

echo [3/3] Building exe (takes a few minutes)...
call ".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --name Slipstack --icon assets\icon.ico --collect-all pillow_heif main.py
if errorlevel 1 goto :fail

echo.
echo [DONE] Executable is at: dist\Slipstack\Slipstack.exe
echo Copy the whole dist\Slipstack folder anywhere you like, then run Slipstack.exe
echo.
echo Opening the dist folder for you...
start "" explorer.exe "%~dp0dist\Slipstack"
echo.
pause
exit /b 0

:fail
echo.
echo [FAILED] Build stopped. Send me the messages above so I can fix it.
echo.
pause
exit /b 1
