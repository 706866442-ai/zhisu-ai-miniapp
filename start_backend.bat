@echo off
setlocal
chcp 65001 >nul

set "ROOT=%~dp0"
set "BACKEND_DIR=%ROOT%backend"

echo [Zhisu] Project root: %ROOT%
echo [Zhisu] Backend dir : %BACKEND_DIR%

if not exist "%BACKEND_DIR%\requirements.txt" (
  echo [ERROR] Cannot find backend\requirements.txt
  echo Please make sure this file is placed in the project root, next to app.json.
  pause
  exit /b 1
)

cd /d "%BACKEND_DIR%"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python was not found. Please install Python 3.11+ and add it to PATH.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
  )
) else (
  echo [1/4] Virtual environment already exists.
)

echo [2/4] Installing backend dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Failed to install requirements.
  pause
  exit /b 1
)

echo [3/4] Starting Zhisu FastAPI backend...
echo [4/4] Open http://127.0.0.1:8000/api/health to check status.
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

pause
