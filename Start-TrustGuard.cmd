@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto dependencies
:install
echo Setting up a local Python 3.12 environment. Internet access is required.
py -3.12 -m venv .venv
if errorlevel 1 goto done
:dependencies
".venv\Scripts\python.exe" -c "import fastapi,uvicorn,httpx2,sklearn,jwt,cryptography" 2>nul
if not errorlevel 1 goto launch
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto done
:launch
".venv\Scripts\python.exe" launch_local.py %*
:result
set "result=%errorlevel%"
pause
exit /b %result%
:done
echo Setup failed. Check Python 3.12 and package access.
pause
exit /b 1
