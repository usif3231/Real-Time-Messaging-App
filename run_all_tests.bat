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

title CSEN 503 - Run All 30 Automated Tests
echo ============================================================
echo   Running All 30 Automated Test Suites
echo ============================================================
echo.

echo [1/3] Person 1 - MessagingCore (12 suites)...
"%PY%" -B -m server.core.test_core
if errorlevel 1 goto :fail
echo.

echo [2/3] Person 2 - Protocols, Auth and Static (8 suites)...
"%PY%" -B -m tests.test_person2
if errorlevel 1 goto :fail
echo.

echo [3/3] Person 4 - SQLite Storage, UserStore and /stats (10 suites)...
"%PY%" -B -m tests.test_storage_metrics
if errorlevel 1 goto :fail
echo.

echo ============================================================
echo   ALL 30/30 TEST SUITES PASSED!
echo ============================================================
echo.
if /i not "%1"=="--nopause" pause
exit /b 0

:fail
echo.
echo ============================================================
echo   [FAIL] One or more tests failed! See error output above.
echo ============================================================
echo.
if /i not "%1"=="--nopause" pause
exit /b 1
