@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Start-TrustGuard.cmd --check first.
  exit /b 1
)
set "DOCKER_CONTEXT=desktop-linux"
echo Starting a temporary Keycloak realm. First use may download the container image.
".venv\Scripts\python.exe" -u keycloak_check.py
exit /b %errorlevel%
