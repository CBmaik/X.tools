@echo off
REM Frontend application startup script
REM Starts the new modular frontend application

echo =======================================
echo        Frontend Application Launcher
echo =======================================

REM Change to script directory
cd /d "%~dp0"

echo Current directory: %cd%

REM Check if Python is installed
echo Checking Python environment...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Error: Python not detected. Please install Python 3.7+ first.
    pause
    exit /b 1
)

echo Python environment detected.

REM Start the application
echo Starting frontend application...
echo Command: python main.py
echo.

REM Run the application
python main.py

REM Handle exit status
if %errorlevel% neq 0 (
    echo.
    echo Error: Application exited with error code: %errorlevel%
    echo Please check error messages and try again.
    pause
    exit /b %errorlevel%
)

echo.
echo Application exited successfully.
pause
