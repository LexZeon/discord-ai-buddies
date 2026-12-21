@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    py -3 deploy.py --desktop
) else (
    python deploy.py --desktop
)
if errorlevel 1 pause
