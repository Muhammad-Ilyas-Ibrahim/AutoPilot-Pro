@echo off
REM Starts AutoPilot Pro without a console window.
cd /d "%~dp0"
start "" pythonw "%~dp0main.py" %*
