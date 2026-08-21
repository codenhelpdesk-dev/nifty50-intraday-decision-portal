@echo off
setlocal
cd /d "%~dp0"

echo ========================================================
echo NIFTY 50 INTRADAY DECISION PORTAL - v13
echo Project: %CD%
echo ========================================================

echo Checking for obsolete symbol ADANIENTERPRISES...
findstr /s /i /n "ADANIENTERPRISES" app\*.py app\*.html config.py >nul
if not errorlevel 1 (
  echo ERROR: Old symbol ADANIENTERPRISES found in THIS folder.
  echo Please use the v13 folder, not an older copy.
  pause
  exit /b 1
)

echo OK: No obsolete symbol found.
echo.
if not exist .venv\Scripts\python.exe python -m venv .venv
call .venv\Scripts\activate
python -m pip install -r requirements.txt
cd app

echo.
echo Starting portal on http://127.0.0.1:8050
start "NIFTY50 Portal" http://127.0.0.1:8050
python -m uvicorn main:app --host 127.0.0.1 --port 8050
endlocal
