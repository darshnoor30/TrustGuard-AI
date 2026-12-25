@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Start-TrustGuard.cmd --check first to install the local dependencies.
  exit /b 1
)
".venv\Scripts\python.exe" -u stage_api.py
exit /b %errorlevel%
