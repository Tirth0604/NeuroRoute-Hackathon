@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .venv || goto failed
  ) else (
    py -3 -m venv .venv || goto failed
  )
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, httpx" >nul 2>&1
if errorlevel 1 (
  echo Installing NeuroRoute dependencies in this project's .venv. First run needs package access.
  ".venv\Scripts\python.exe" -m pip install -e . || goto failed
)
".venv\Scripts\python.exe" -m neuroroute --discover --open %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Could not start NeuroRoute. Check that Python 3.10 or newer is installed and that the selected port is free.
exit /b 1
