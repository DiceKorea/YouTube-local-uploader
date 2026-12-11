@echo off
cd /d "%~dp0"
title YouTube Local Uploader (Watching) - Do Not Close
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" uploader.py
) else (
  python uploader.py
)
pause
