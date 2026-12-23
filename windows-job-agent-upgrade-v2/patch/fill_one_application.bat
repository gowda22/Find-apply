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
".venv\Scripts\python.exe" -m agent.cli apply "%~1" --hold
if errorlevel 1 echo The application was not completed. Read the message above.
echo.
echo Keep application proof / employer confirmation before marking it APPLIED.
pause
