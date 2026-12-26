@echo off
setlocal
cd /d "%~dp0"
echo ========================================
echo        SMARTPARK - FIRST TIME SETUP
echo ========================================
py --version
if errorlevel 1 (
  echo Python was not found. Install Python 3.10 or newer and select Add Python to PATH.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -m venv .venv
  if errorlevel 1 goto failed
)
echo Installing project libraries...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo.
echo Setup completed. Double-click run_windows.bat to start SMARTPARK.
pause
exit /b 0
:failed
echo.
echo Setup failed. Check your internet connection and Python installation, then run this file again.
pause
exit /b 1
