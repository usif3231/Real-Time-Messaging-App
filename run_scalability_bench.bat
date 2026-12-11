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

title CSEN 503 - Scalability Benchmark (1 to 50 Clients)
echo ============================================================
echo   Running WebSocket vs. HTTP Scalability Benchmark (1..50)
echo ============================================================
echo.

"%PY%" -B -m server.core.scalability_bench --clients 1 5 10 25 50 --messages 10
if errorlevel 1 (
    echo.
    echo [ERROR] Scalability benchmark failed.
    if /i not "%1"=="--nopause" pause
    exit /b 1
)

echo.
if /i not "%1"=="--nopause" pause
exit /b 0
