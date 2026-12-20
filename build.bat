@echo off
setlocal
cd /d "%~dp0"
if not exist "build\temp" mkdir "build\temp"
set "TEMP=%CD%\build\temp"
set "TMP=%TEMP%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYEXE="
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PYEXE=%CD%\.venv\Scripts\python.exe"
)
if defined PYEXE goto run
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 (
  set "PYEXE=py -3"
  goto run_launcher
)
python -c "import sys" >nul 2>nul
if not errorlevel 1 (
  set "PYEXE=python"
  goto run_launcher
)
echo Python not found. Install Python and run build.bat again.
goto fail
:run
"%PYEXE%" maintenance.py build
goto done
:run_launcher
%PYEXE% maintenance.py build
:done
if errorlevel 1 goto fail
if /I not "%~1"=="--update" pause
exit /b 0
:fail
echo Build failed. See logs\update.log.
if /I not "%~1"=="--update" pause
exit /b 1
