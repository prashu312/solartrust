@echo off
rem Double-click to start SolarTrust. Close this window to stop it.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo The Python environment is missing. Follow SETUP_GUIDE.md first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe scripts\solartrust.py start --open %*
pause
