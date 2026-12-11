@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  YouTube Local Uploader - Setup
echo ============================================
echo.

set "PY_CMD="
where python >nul 2>nul
if not errorlevel 1 set "PY_CMD=python"
if "%PY_CMD%"=="" (
  where py >nul 2>nul
  if not errorlevel 1 set "PY_CMD=py -3"
)

if "%PY_CMD%"=="" (
  echo [X] Python 3.11+ was not found in PATH.
  echo     Install Python from https://www.python.org/downloads/
  echo     and check "Add python.exe to PATH".
  pause
  exit /b 1
)

echo [1/3] Creating virtual environment (.venv)...
%PY_CMD% -m venv .venv
if errorlevel 1 goto :fail

echo [2/3] Installing required packages...
call .venv\Scripts\python.exe -m pip install --upgrade pip
call .venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto :fail

echo [3/3] Installing Playwright Chromium...
call .venv\Scripts\python.exe -m playwright install chromium
if errorlevel 1 goto :fail

echo.
echo ============================================
echo  Setup complete! Next, run login_once.bat
echo ============================================
pause
exit /b 0

:fail
echo.
echo [X] Setup failed. Check the messages above.
pause
exit /b 1
