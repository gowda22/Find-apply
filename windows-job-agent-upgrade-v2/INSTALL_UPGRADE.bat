@echo off
chcp 65001 >nul
color 1F
echo =============================================
echo   JobPilot - Fresher IT Agent v2 Upgrade
 echo =============================================
echo.
echo This upgrade preserves your private profile, jobs database,
echo existing resumes, and Windows 9 PM schedule.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 (
  color 4F
  echo.
  echo Upgrade could not be completed. Your existing agent is unchanged or backed up.
) else (
  color 2F
  echo.
  echo DONE. Open your existing run_dashboard.bat to see the new JobPilot screen.
)
echo.
pause
