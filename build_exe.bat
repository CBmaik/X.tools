@echo off
setlocal EnableExtensions EnableDelayedExpansion

cd /d "%~dp0"
set "ROOT=%CD%"
set "APP_NAME=ST-Frontend"
set "DIST_EXE=%ROOT%\dist\%APP_NAME%.exe"
set "VENV_DIR=%ROOT%\.build-venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "PW_DST=%ROOT%\dist\ms-playwright"

echo ============================================================
echo   ST Frontend Preview - build
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.11+ and add it to PATH.
    exit /b 1
)
for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do echo [OK] Python %%v

if not exist "%ROOT%\main.py" (
    echo [ERROR] main.py not found.
    exit /b 1
)
if not exist "%ROOT%\ST.spec" (
    echo [ERROR] ST.spec not found.
    exit /b 1
)

if not exist "%VENV_PY%" (
    echo [STEP] Create build venv ...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 exit /b 1
)

echo [STEP] Install dependencies ...
"%VENV_PY%" -m pip install -q -r "%ROOT%\requirements.txt" -r "%ROOT%\build-requirements.txt"
if errorlevel 1 (
    echo [ERROR] pip install failed.
    exit /b 1
)

taskkill /IM "%APP_NAME%.exe" /F >nul 2>&1
if /i not "%~1"=="fast" if exist "%ROOT%\build" rmdir /s /q "%ROOT%\build"
if exist "%DIST_EXE%" del /f /q "%DIST_EXE%" >nul 2>&1
if not exist "%ROOT%\dist" mkdir "%ROOT%\dist"

echo [STEP] PyInstaller ...
set "PI_ARGS=--noconfirm"
if /i not "%~1"=="fast" set "PI_ARGS=--noconfirm --clean"
"%VENV_PY%" -m PyInstaller "%ROOT%\ST.spec" %PI_ARGS%
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)
if not exist "%DIST_EXE%" (
    echo [ERROR] Missing output: %DIST_EXE%
    exit /b 1
)

if not exist "%ROOT%\dist\config" mkdir "%ROOT%\dist\config"
if not exist "%ROOT%\dist\data" mkdir "%ROOT%\dist\data"
if not exist "%ROOT%\dist\logs" mkdir "%ROOT%\dist\logs"

set "PW_OK=0"
for /d %%D in ("%PW_DST%\chromium-*") do set "PW_OK=1"
if "!PW_OK!"=="0" (
    echo [STEP] Playwright Chromium ...
    if not exist "%PW_DST%" mkdir "%PW_DST%"
    set "PLAYWRIGHT_BROWSERS_PATH=%PW_DST%"
    "%VENV_PY%" -m playwright install chromium
    if errorlevel 1 (
        echo [ERROR] playwright install chromium failed.
        exit /b 1
    )
)

for %%A in ("%DIST_EXE%") do set /a EXE_MB=%%~zA/1048576
echo.
echo ============================================================
echo   Build OK: %DIST_EXE% ^(about !EXE_MB! MB^)
echo   Ship the whole dist\ folder ^(exe + ms-playwright + config/data/logs^)
echo   Tip: build_exe.bat fast  skips PyInstaller --clean
echo ============================================================
echo.
exit /b 0
