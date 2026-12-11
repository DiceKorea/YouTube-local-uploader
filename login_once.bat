@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" uploader.py --login
) else (
  python uploader.py --login
)
pause
