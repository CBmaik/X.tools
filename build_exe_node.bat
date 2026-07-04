@echo off
setlocal EnableExtensions

cd /d "%~dp0"
set "ROOT=%CD%"
set "APP_NAME=ST-Frontend"
set "SPEC_FILE=%ROOT%\ST.spec"
set "DIST_EXE=%ROOT%\dist\%APP_NAME%.exe"
set "BUILD_DIR=%ROOT%\build"
set "DIST_DIR=%ROOT%\dist"
set "VENV_DIR=%ROOT%\.build-venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "PW_DST=%DIST_DIR%\ms-playwright"
set "BUILD_MODE=full"
set "START_TS="

if /i "%~1"=="fast" set "BUILD_MODE=fast"
if /i "%~1"=="clean" set "BUILD_MODE=clean"

for /f %%t in ('powershell -NoProfile -Command "[int][double]::Parse((Get-Date -UFormat %%s))"') do set "START_TS=%%t"

echo ============================================================
echo   ST Frontend Preview - single-file build [!BUILD_MODE!]
echo ============================================================
echo.

call :require_python || exit /b 1
call :require_files || exit /b 1
call :ensure_venv || exit /b 1
call :install_deps || exit /b 1
call :prepare_output || exit /b 1
call :run_pyinstaller || exit /b 1
call :prepare_runtime || exit /b 1
call :verify_output || exit /b 1
call :print_summary

endlocal
exit /b 0

:require_python
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.11+ and add it to PATH.
    exit /b 1
)
for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set "PYVER=%%v"
echo [OK] Python !PYVER!
exit /b 0

:require_files
if not exist "%ROOT%\main.py" (
    echo [ERROR] main.py not found. Run this script from the project root.
    exit /b 1
)
if not exist "%SPEC_FILE%" (
    echo [ERROR] Missing PyInstaller spec: %SPEC_FILE%
    exit /b 1
)
if not exist "%ROOT%\build-requirements.txt" (
    echo [ERROR] Missing build-requirements.txt
    exit /b 1
)
exit /b 0

:ensure_venv
echo.
echo [STEP 1/6] Prepare build venv ...
if not exist "%VENV_PY%" (
    python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create venv: %VENV_DIR%
        exit /b 1
    )
    if exist "%VENV_DIR%\.deps.stamp" del /f /q "%VENV_DIR%\.deps.stamp"
)
echo [OK] %VENV_DIR%
exit /b 0

:install_deps
echo.
echo [STEP 2/6] Install build dependencies ...
for /f "delims=" %%r in ('"%VENV_PY%" "%ROOT%\build_deps_stamp.py" check') do set "DEPS_ACTION=%%r"
if /i "!DEPS_ACTION!"=="skip" (
    echo [OK] requirements unchanged, skip pip install
    exit /b 0
)

"%VENV_PY%" -m pip install --upgrade pip -q
if errorlevel 1 goto pip_fail

"%VENV_PY%" -m pip install -r "%ROOT%\requirements.txt" -r "%ROOT%\build-requirements.txt" -q
if errorlevel 1 goto pip_fail

"%VENV_PY%" "%ROOT%\build_deps_stamp.py" write
echo [OK] pip install complete
exit /b 0

:prepare_output
echo.
echo [STEP 3/6] Prepare output directories ...
taskkill /IM "%APP_NAME%.exe" /F >nul 2>&1

if /i "%BUILD_MODE%"=="clean" (
    if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%"
    if exist "%DIST_DIR%" rmdir /s /q "%DIST_DIR%"
) else if /i "%BUILD_MODE%"=="full" (
    if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%"
)

call :delete_dist_exe
if not exist "%DIST_DIR%" mkdir "%DIST_DIR%"
echo [OK] output ready
exit /b 0

:delete_dist_exe
if not exist "%DIST_EXE%" exit /b 0
del /f /q "%DIST_EXE%" >nul 2>&1
if not exist "%DIST_EXE%" exit /b 0
echo [WARN] waiting for %APP_NAME%.exe to release ...
taskkill /IM "%APP_NAME%.exe" /F >nul 2>&1
timeout /t 2 /nobreak >nul
del /f /q "%DIST_EXE%" >nul 2>&1
if exist "%DIST_EXE%" (
    echo [ERROR] cannot delete locked file: %DIST_EXE%
    exit /b 1
)
exit /b 0

:run_pyinstaller
echo.
echo [STEP 4/6] PyInstaller build ...
set "PI_ARGS=--noconfirm"
if /i not "%BUILD_MODE%"=="fast" set "PI_ARGS=--noconfirm --clean"

"%VENV_PY%" -m PyInstaller "%SPEC_FILE%" %PI_ARGS%
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

if not exist "%DIST_EXE%" (
    echo [ERROR] build finished but exe missing: %DIST_EXE%
    exit /b 1
)
for %%A in ("%DIST_EXE%") do set "EXE_SIZE=%%~zA"
set /a EXE_SIZE_MB=!EXE_SIZE! / 1048576
echo [OK] exe built ^(!EXE_SIZE_MB! MB^)
exit /b 0

:prepare_runtime
echo.
echo [STEP 5/6] Runtime folders + Playwright Chromium ...
if not exist "%DIST_DIR%\config" mkdir "%DIST_DIR%\config"
if not exist "%DIST_DIR%\data" mkdir "%DIST_DIR%\data"
if not exist "%DIST_DIR%\logs" mkdir "%DIST_DIR%\logs"

set "PW_READY=0"
if exist "%PW_DST%" (
    for /d %%D in ("%PW_DST%\chromium-*") do set "PW_READY=1"
)

if "!PW_READY!"=="1" (
    echo [OK] Playwright Chromium already present
    exit /b 0
)

if not exist "%PW_DST%" mkdir "%PW_DST%"
set "PLAYWRIGHT_BROWSERS_PATH=%PW_DST%"
"%VENV_PY%" -m playwright install chromium
if errorlevel 1 (
    echo [ERROR] playwright install chromium failed.
    exit /b 1
)
echo [OK] Playwright Chromium installed to dist\ms-playwright
exit /b 0

:verify_output
echo.
echo [STEP 6/6] Verify dist output ...
"%VENV_PY%" "%ROOT%\build_verify.py"
if errorlevel 1 exit /b 1
exit /b 0

:print_summary
for /f %%t in ('powershell -NoProfile -Command "[int][double]::Parse((Get-Date -UFormat %%s))"') do set "END_TS=%%t"
set /a ELAPSED=!END_TS!-!START_TS!

echo.
echo ============================================================
echo   Build succeeded ^(!ELAPSED!s^)
echo   Output: %DIST_EXE%
echo   Size: about !EXE_SIZE_MB! MB
echo.
echo   Run: dist\%APP_NAME%.exe
echo   Ship entire dist\ folder:
echo     %APP_NAME%.exe
echo     ms-playwright\   ALM browser login
echo     config\ data\ logs\
echo.
echo   Tips:
echo     build_exe.bat fast   incremental PyInstaller cache
echo     build_exe.bat clean  full rebuild + refresh browsers
echo   Runtime data (config/data/logs) is created beside exe on first run.
echo   PyInstaller unpacks to system TEMP; dist stays clean after exit.
echo ============================================================
echo.
exit /b 0

:pip_fail
echo [ERROR] pip install failed. Check network or proxy settings.
exit /b 1
