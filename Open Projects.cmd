@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B projects.py --desktop --open --workstation
) else (
  python -B projects.py --desktop --open --workstation
)
if errorlevel 1 (
  echo.
  echo Check the installation instructions for Projects in README.md.
  echo To use local defaults, move any projects.local.json beside app to a safe location.
  pause
)
