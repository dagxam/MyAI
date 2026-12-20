@echo off
setlocal
cd /d "%~dp0"
if not exist "build\temp" mkdir "build\temp"
set "TEMP=%CD%\build\temp"
set "TMP=%TEMP%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
  if not errorlevel 1 goto venv
)
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 goto launcher
python -c "import sys" >nul 2>nul
if not errorlevel 1 goto python
echo Python not found. Install Python and retry.
goto fail
:venv
".venv\Scripts\python.exe" maintenance.py update
goto done
:launcher
py -3 maintenance.py update
goto done
:python
python maintenance.py update
:done
if errorlevel 1 goto fail
exit /b 0
:fail
echo Update failed. See logs\update.log.
pause
exit /b 1
