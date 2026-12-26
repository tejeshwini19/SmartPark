@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run setup_windows.bat first.
  pause
  exit /b 1
)
echo Starting SMARTPARK at http://127.0.0.1:5000
".venv\Scripts\python.exe" -m py_compile app.py database.py parking_slots.py
if errorlevel 1 (
  echo A Python syntax error was found. Read the message above.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
pause
