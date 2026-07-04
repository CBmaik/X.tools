@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "APP_NAME=X.tools"
set "PACK_DIR=pack"
set "BUILD_DIR=%PACK_DIR%\build"
set "DIST_DIR=%PACK_DIR%\dist"
set "SPEC_FILE=%PACK_DIR%\X.tools.spec"
set "EXE_PATH=%DIST_DIR%\%APP_NAME%.exe"

echo ============================================
echo  X.tools Build Script
echo ============================================
echo.

rem ---- [1/4] Pre-build checks ----
echo [1/4] Checking prerequisites...

python --version >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] Python not found in PATH.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do set "PY_VER=%%v"
echo   [OK]   %PY_VER%

python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] PyInstaller not installed. Run: pip install pyinstaller
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('python -m PyInstaller --version 2^>^&1') do set "PI_VER=%%v"
echo   [OK]   PyInstaller %PI_VER%

if not exist "main.py" (
    echo   [FAIL] Entry file "main.py" not found in "%CD%".
    pause
    exit /b 1
)
echo   [OK]   Entry: main.py

if not exist "%SPEC_FILE%" (
    echo   [FAIL] Spec file "%SPEC_FILE%" not found.
    pause
    exit /b 1
)
echo   [OK]   Spec: %SPEC_FILE%

if exist "creatives\X.tools.ico" (
    echo   [OK]   Icon: creatives\X.tools.ico
) else (
    echo   [WARN] creatives\X.tools.ico not found. EXE will use default icon.
)

if not exist "%PACK_DIR%" mkdir "%PACK_DIR%"

rem ---- [2/4] Build ----
echo.
echo [2/4] Building %APP_NAME% as a single executable...
echo   Output: %EXE_PATH%
echo.

python -m PyInstaller --noconfirm --clean --workpath "%BUILD_DIR%" --distpath "%DIST_DIR%" "%SPEC_FILE%"

set "BUILD_EXIT=%ERRORLEVEL%"
echo.

rem ---- [3/4] Verify ----
echo [3/4] Verifying build...

if not "%BUILD_EXIT%"=="0" (
    echo   [FAIL] PyInstaller exited with code %BUILD_EXIT%.
    echo   See console output above for details.
    pause
    exit /b %BUILD_EXIT%
)

if not exist "%EXE_PATH%" (
    echo   [FAIL] Build command finished, but "%EXE_PATH%" was not found.
    pause
    exit /b 1
)

for %%I in ("%EXE_PATH%") do set "EXE_SIZE_BYTES=%%~zI"
set /a "EXE_SIZE_MB=EXE_SIZE_BYTES/1048576"
echo   [OK]   Executable created: !EXE_SIZE_MB! MB

rem ---- [4/4] Done ----
echo.
echo [4/4] Build completed successfully.
echo ============================================
echo  Executable: %CD%\%EXE_PATH%
echo  Size:       !EXE_SIZE_MB! MB
echo ============================================
echo.
echo Runtime data folders expected next to the executable:
echo   config\
echo   logs\
echo   MessageBody\
echo.
pause
exit /b 0
