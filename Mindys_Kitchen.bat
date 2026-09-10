@echo off
REM --- Double-click me to start Mindy's Kitchen ---
cd /d "%~dp0"
python server.py
echo.
echo (This window can be closed to stop the app.)
pause
