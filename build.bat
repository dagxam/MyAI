@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
py -m venv .venv
if errorlevel 1 python -m venv .venv
if errorlevel 1 goto fail
:deps
.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt || goto fail
.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name MyAI desktop.py || goto fail
copy /Y dist\MyAI.exe MyAI.exe || goto fail
echo Build complete: MyAI.exe
if /I not "%~1"=="--update" pause
exit /b 0
:fail
echo Build failed.
if /I not "%~1"=="--update" pause
exit /b 1
