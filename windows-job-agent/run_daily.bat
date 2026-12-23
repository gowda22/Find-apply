@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python -m agent.cli daily >> private\daily.log 2>&1
