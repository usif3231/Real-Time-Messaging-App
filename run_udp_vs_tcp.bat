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

title CSEN 503 - Live UDP vs. TCP Benchmark
echo ============================================================
echo   Running Raw UDP vs. TCP Benchmark (300 x 64-byte JSON msgs)
echo ============================================================
echo.

"%PY%" -B -m bench.udp_tcp.compare --count 300
if errorlevel 1 (
    echo.
    echo [ERROR] Benchmark failed.
    if /i not "%1"=="--nopause" pause
    exit /b 1
)

echo.
echo Chart saved to: bench\udp_tcp\comparison_chart.svg
if /i not "%1"=="--nopause" (
    if exist "bench\udp_tcp\comparison_chart.svg" start "" "bench\udp_tcp\comparison_chart.svg"
    pause
)
exit /b 0
