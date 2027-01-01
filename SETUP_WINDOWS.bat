@echo off
setlocal
cd /d "%~dp0"
echo.
echo ========================================
echo        Clover Lab Windows Setup
echo ========================================
echo.

where py >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python launcher "py" was not found.
    echo Install Python 3.11 or newer, then run this file again.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating Clover virtual environment...
    py -3 -m venv .venv
    if errorlevel 1 goto :fail
) else (
    echo [1/4] Existing virtual environment found.
)

echo [2/4] Installing Clover Lab and desktop dependencies...
call ".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 goto :fail

echo [3/4] Running core self-tests...
call ".venv\Scripts\python.exe" -m pip install pytest
if errorlevel 1 goto :fail
set PYTHONPATH=src
call ".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 goto :fail

echo [4/4] Running Clover Doctor...
call ".venv\Scripts\python.exe" -m clover_lab.doctor
if errorlevel 1 goto :fail

echo.
echo [OK] Clover Lab is installed, core tests passed, and Clover Doctor completed.
echo Start with TRY_PRACTICE.bat for scripted replies or RUN_CLOVER_WINDOWS.bat for a real engine.
echo.
pause
exit /b 0

:fail
echo.
echo [ERROR] Clover setup stopped because a command failed.
echo If reporting the error, remove local paths and credentials first.
echo.
pause
exit /b 1
