@echo off
call "%~dp0Start-TrustGuard.cmd" --postgres
exit /b %errorlevel%
