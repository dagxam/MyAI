@echo off
cd /d "%~dp0"
timeout /t 3 /nobreak >nul
where git >nul 2>nul
if errorlevel 1 (
  echo Git is not installed or not on PATH. Install Git for Windows.
  goto fail
)
git rev-parse --is-inside-work-tree >nul 2>nul || goto fail
git fetch origin main || goto fail
git merge --ff-only origin/main || goto fail
call build.bat --update
if errorlevel 1 goto fail
start "" "%~dp0MyAI.exe"
exit /b 0
:fail
echo Update failed. Existing data and executable were not intentionally removed.
pause
exit /b 1
