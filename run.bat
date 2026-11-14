@echo off
setlocal
cd /d "%~dp0"
title Slipstack (dev)

rem Development launcher: runs straight from source, no packaging needed.
rem Change any file under app\ then double-click this again to see the result.

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Python not found. Install Python 3.10+ and tick
        echo "Add python.exe to PATH", or run build.bat once to create .venv.
        pause
        exit /b 1
    )
    python main.py
)

if errorlevel 1 pause
