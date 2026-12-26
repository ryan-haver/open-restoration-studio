@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B studio.py --desktop --open
) else (
  python -B studio.py --desktop --open
)
if errorlevel 1 (
  echo.
  echo See README.md for local setup and project checks.
  pause
)
