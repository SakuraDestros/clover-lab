@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto :fail
echo Clover Lab 0.0.8rc2 - Tandem launcher
if not exist "windows_start.py" goto :unpack
if not exist "src\clover_lab\ui\tandem.py" goto :unpack
set "CLOVER_PY=%CD%\.venv\Scripts\python.exe"
if exist "%CLOVER_PY%" goto :run
if not exist "C:\Clover\.venv\pyvenv.cfg" goto :missing
if not exist "C:\Clover\src\clover_lab\__init__.py" goto :missing
set "CLOVER_PY=C:\Clover\.venv\Scripts\python.exe"
if not exist "%CLOVER_PY%" goto :missing
echo Reusing the installed dependencies in C:\Clover\.venv
:run
"%CLOVER_PY%" -I -B -u -X utf8 "windows_start.py" practice
if errorlevel 1 goto :fail
exit /b 0
:unpack
echo Extract the whole ZIP to its own writable folder before starting.
goto :fail
:missing
where py >nul 2>nul
if errorlevel 1 goto :no_launcher
py -3 -I -B -u -X utf8 "windows_start.py" practice
if errorlevel 1 goto :fail
exit /b 0
:no_launcher
echo No Clover virtual environment found. Run SETUP_WINDOWS.bat here once.
goto :fail
:fail
echo Clover stopped. Read the first error above before trying again.
pause
exit /b 1
