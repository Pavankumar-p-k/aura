@echo off
cd /d "%~dp0"
call apps\backend\venv\Scripts\activate.bat
python scripts\daily_check.py
deactivate
echo.
echo  Launching UI...
start "" /d "%~dp0apps\desktop" cmd /c "npm run dev"
