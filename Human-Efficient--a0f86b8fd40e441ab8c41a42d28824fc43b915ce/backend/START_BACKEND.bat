@echo off
setlocal
cd /d "%~dp0"

echo ========================================
echo Human Efficient Project - FastAPI Backend
echo ========================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: Python virtual environment not found.
    echo Create it first with:
    echo   py -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

echo Checking backend import...
.venv\Scripts\python.exe -c "from app.main import app; print('Backend import OK')"
if errorlevel 1 (
    echo.
    echo Backend import failed. See the error above.
    pause
    exit /b 1
)

echo.
echo Starting FastAPI on http://127.0.0.1:8200
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8200

pause
