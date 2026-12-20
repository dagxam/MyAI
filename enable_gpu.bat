@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  echo Build MyAI first using build.bat.
  pause
  exit /b 1
)
echo Installing optional CUDA 12 runtime and CuPy in the local environment.
echo This may download large packages. No pretrained AI or model is downloaded.
".venv\Scripts\python.exe" -m pip install "cupy-cuda12x[ctk]"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" gpu_worker.py --probe
if errorlevel 1 goto failed
echo GPU test passed. MyAI will try CUDA when training its word model.
pause
exit /b 0
:failed
echo CUDA setup/test failed. MyAI will still train on CPU.
pause
exit /b 1
