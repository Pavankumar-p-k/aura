@echo off
title AURA OS Launcher
cd /d "%~dp0"

echo ============================================
echo        AURA OS — Production Launcher
echo ============================================
echo.

:: Check if venv exists
if not exist apps\backend\venv\Scripts\activate.bat (
    echo [ERROR] Backend virtual environment not found.
    echo Run: cd apps\backend ^&^& python -m venv venv
    pause
    exit /b 1
)

:: Check for .env
if not exist apps\backend\.env (
    echo [WARN] Backend .env not found. Copying from .env.example...
    copy apps\backend\.env.example apps\backend\.env >nul 2>&1
)

:: Check if node_modules exist
if not exist apps\desktop\node_modules (
    echo [INFO] Installing frontend dependencies...
    cd apps\desktop
    call npm install
    cd "%~dp0"
)

:: Run Alembic migrations
echo [1/4] Running database migrations...
cd apps\backend
call venv\Scripts\activate.bat
alembic upgrade head
if %errorlevel% neq 0 (
    echo [WARN] Migration may have failed. Check your database connection.
)
deactivate
cd "%~dp0"

:: Start backend
echo [2/4] Starting AURA backend...
start "AURA Backend" /min cmd /c "cd apps\backend && venv\Scripts\activate.bat && uvicorn main:app --host 0.0.0.0 --port 8000"
echo       Backend starting at http://localhost:8000
echo.

:: Wait for backend
echo [3/4] Waiting for backend to be ready...
:wait_loop
timeout /t 2 /nobreak >nul
powershell -Command "try { $r = Invoke-WebRequest -Uri 'http://localhost:8000/health' -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1" >nul 2>&1
if %errorlevel% neq 0 (
    echo       Still waiting...
    goto wait_loop
)
echo       Backend is ready!

:: Start frontend
echo [4/4] Launching AURA desktop...
cd apps\desktop
start "AURA Desktop" cmd /c "npm run dev"

cd "%~dp0"
echo.
echo ============================================
echo  AURA OS is running!
echo  Backend:  http://localhost:8000
echo  Frontend: http://localhost:5173
echo  Dashboard: double-click daily_check.bat
echo ============================================
echo.
echo Press any key to stop all services...
pause >nul

:: Cleanup
echo Stopping services...
taskkill /f /im python.exe >nul 2>&1
taskkill /f /im node.exe >nul 2>&1
echo Done.
