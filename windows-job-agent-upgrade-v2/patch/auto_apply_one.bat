@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo ERROR: Python environment missing. Run setup_windows.bat first.
  pause
  exit /b 1
)
if "%~1"=="" (
  echo ERROR: No job key supplied by dashboard.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m agent.cli apply "%~1" --submit
if errorlevel 1 echo Auto submission was blocked. Read the message above.
echo.
echo Job status is only APPLIED when an employer acknowledgment is detected.
pause
