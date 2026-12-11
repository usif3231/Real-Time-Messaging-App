@echo off
setlocal
cd /d "%~dp0"

set "PY="
python --version >nul 2>nul && set "PY=python"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY py --version >nul 2>nul && set "PY=py"
if not defined PY (
    echo [ERROR] Python 3 not found. Please install Python 3.11+ and try again.
    pause
    exit /b 1
)

title CSEN 503 Messaging Server (Port 8080)
echo ============================================================
echo   Starting CSEN 503 Real-Time Messaging Server (Keep DB)
echo   Stats dashboard: http://127.0.0.1:8080/stats
echo   Press CTRL+C to stop the server.
echo ============================================================
echo.

start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8080/stats"
"%PY%" -B -m server.main --host 0.0.0.0 --port 8080 --db chat.db
echo.
pause
