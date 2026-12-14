@echo off
title DRAWCAD PRO - Build
echo ===============================================
echo   DRAWCAD PRO - Building Windows application
echo ===============================================
where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo Python is not installed.
  echo 1. Go to https://www.python.org/downloads/
  echo 2. Install it and TICK "Add python.exe to PATH"
  echo 3. Run this file again.
  pause
  exit /b 1
)
python -m venv venv
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller
python build_exe.py
if errorlevel 1 (
  echo BUILD FAILED. Take a screenshot of this window and send it.
  pause
  exit /b 1
)
echo.
echo DONE. Your program is in:  dist\DRAWCADPRO\DRAWCADPRO.exe
pause
