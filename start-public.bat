@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul
    if errorlevel 1 (python -m venv .venv) else (py -3 -m venv .venv)
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,11); import streamlit, httpx, dotenv" >nul 2>nul
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip --version >nul 2>nul
    if errorlevel 1 (
        where uv >nul 2>nul
        if errorlevel 1 goto failed
        uv pip install --python ".venv\Scripts\python.exe" -r requirements-public.txt
        if errorlevel 1 goto failed
    ) else (
        ".venv\Scripts\python.exe" -m pip install -r requirements-public.txt
        if errorlevel 1 goto failed
    )
)
".venv\Scripts\python.exe" -m streamlit run public_app.py --server.address 127.0.0.1 --server.port 8502 --server.headless true
exit /b %errorlevel%
:failed
echo SeedLit could not start. Check Python 3.11+ and dependency installation.
pause
exit /b 1

