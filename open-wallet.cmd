@echo off
setlocal

cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo MAXSAVE membutuhkan .venv. Selesaikan instalasi Python terlebih dahulu.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m maxsave.wallet_ui --open-browser %*
if errorlevel 1 (
    pause
    exit /b 1
)
