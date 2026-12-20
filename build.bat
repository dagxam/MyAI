@echo off
cd /d "%~dp0"
py -m venv .venv || goto fail
.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt || goto fail
.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name MyAI desktop.py || goto fail
copy /Y dist\MyAI.exe MyAI.exe || goto fail
echo Build complete: MyAI.exe
pause
exit /b 0
:fail
echo Build failed.
pause
exit /b 1
