@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "APP_NAME=X.tools"
set "PACK_DIR=pack"
set "BUILD_DIR=%PACK_DIR%\build"
set "DIST_DIR=%PACK_DIR%\dist"
set "SPEC_FILE=%PACK_DIR%\X.tools.spec"
set "EXE_PATH=%DIST_DIR%\%APP_NAME%.exe"
set "PERF_ZIP=%DIST_DIR%\pagePerformance-addon.zip"
if not defined BUILD_PERF_ADDON set "BUILD_PERF_ADDON=0"
rem Test management tab is omitted from release EXE by default (still available in source runs).
if not defined INCLUDE_TEST_MGMT set "INCLUDE_TEST_MGMT=0"
set "FORCE_ICON=0"

:parse_args
if "%~1"=="" goto args_done
if /I "%~1"=="--force-icon" set "FORCE_ICON=1"
if /I "%~1"=="--with-perf-addon" set "BUILD_PERF_ADDON=1"
if /I "%~1"=="--with-test-mgmt" set "INCLUDE_TEST_MGMT=1"
if /I "%~1"=="--without-test-mgmt" set "INCLUDE_TEST_MGMT=0"
shift
goto parse_args
:args_done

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

rem Icon: only regenerate when ICO missing, or --force-icon
if exist "creatives\X.tools.ico" (
    if "%FORCE_ICON%"=="1" (
        if exist "creatives\X.tools.png" (
            echo   [..]   Regenerating icon (--force-icon^)...
            python scripts\generate_app_icon.py
        )
    )
    echo   [OK]   Icon: creatives\X.tools.ico
) else (
    if exist "creatives\X.tools.png" (
        echo   [..]   Generating missing icon from PNG...
        python scripts\generate_app_icon.py
    )
    if exist "creatives\X.tools.ico" (
        echo   [OK]   Icon: creatives\X.tools.ico
    ) else (
        echo   [WARN] creatives\X.tools.ico not found. EXE will use default icon.
    )
)

if not exist "%PACK_DIR%" mkdir "%PACK_DIR%"

rem ---- Build-time feature flags (components.common.packaged_features) ----
echo.
if /I "%INCLUDE_TEST_MGMT%"=="1" (
    echo   [OK]   INCLUDE_TEST_MGMT=1 ^(测试管理 tab 将打入 EXE^)
) else (
    set "INCLUDE_TEST_MGMT=0"
    echo   [OK]   INCLUDE_TEST_MGMT=0 ^(打包排除测试管理 tab^)
)
python scripts\set_packaged_features.py --include-test-mgmt %INCLUDE_TEST_MGMT%
if errorlevel 1 (
    echo   [FAIL] Failed to write packaged_features.py
    pause
    exit /b 1
)

rem ---- Unlock previous EXE (WinError 32 if still running / locked) ----
echo.
echo   Preparing output path...
if exist "%DIST_DIR%" del /f /q "%DIST_DIR%\%APP_NAME%.stale.*.exe" >nul 2>&1
taskkill /F /IM "%APP_NAME%.exe" /T >nul 2>&1
rem Brief wait so the OS releases the file handle after taskkill.
ping 127.0.0.1 -n 2 >nul
if exist "%EXE_PATH%" del /f /q "%EXE_PATH%" >nul 2>&1
if exist "%EXE_PATH%" (
    rem Rename leftover locked binary so PyInstaller can write a new EXE.
    set "STALE_NAME=%APP_NAME%.stale.!RANDOM!.exe"
    ren "%EXE_PATH%" "!STALE_NAME!" >nul 2>&1
    if exist "%EXE_PATH%" (
        echo   [FAIL] "%EXE_PATH%" is locked by another process.
        echo          Close X.tools / any antivirus scan on that file, then retry.
        pause
        exit /b 1
    )
    echo   [OK]   Previous EXE was locked; renamed to !STALE_NAME!
) else (
    echo   [OK]   Output path is writable
)

rem ---- [2/4] Build ----
echo.
echo [2/4] Building %APP_NAME% as a single executable...
echo   Output: %EXE_PATH%
echo.

python -m PyInstaller --noconfirm --clean --workpath "%BUILD_DIR%" --distpath "%DIST_DIR%" "%SPEC_FILE%"

set "BUILD_EXIT=%ERRORLEVEL%"

rem Always restore source-tree default so local runs keep 测试管理.
python scripts\set_packaged_features.py --include-test-mgmt 1 >nul 2>&1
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

python scripts\verify_exe_icon.py "%EXE_PATH%"
if errorlevel 1 (
    echo   [WARN] Executable icon verification failed.
) else (
    echo   [OK]   Executable icon resources verified.
)

python scripts\probe_shell_icon.py "%EXE_PATH%"
if errorlevel 1 (
    echo   [WARN] Shell icon probe failed.
) else (
    echo   [OK]   Shell icon probe completed.
)

call scripts\refresh_shell_icon_cache.bat

rem Optional page-performance addon (same pack\dist as EXE)
if "%BUILD_PERF_ADDON%"=="1" (
    echo.
    echo   Building pagePerformance addon zip...
    powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\build_perf_addon.ps1" -OutDir "%CD%\%DIST_DIR%"
    if errorlevel 1 (
        echo   [WARN] pagePerformance addon build failed; main EXE is still available.
    ) else if exist "%PERF_ZIP%" (
        echo   [OK]   Addon: %PERF_ZIP%
    )
)

rem ---- [4/4] Done ----
echo.
echo [4/4] Build completed successfully.
echo ============================================
echo  Executable: %CD%\%EXE_PATH%
echo  Size:       !EXE_SIZE_MB! MB
if exist "%PERF_ZIP%" echo  Addon zip:  %CD%\%PERF_ZIP%
echo ============================================
echo.
echo Runtime folders created next to the executable on first run:
echo   config\
echo   logs\
echo   MessageBody\
echo   data\                    ^(ALM SQLite / pagePerformance runtime^)
echo.
echo Optional sidecar for 页面性能:
echo   addons\pagePerformance\  ^(extract pagePerformance-addon.zip into addons\^)
echo.
echo Release checklist:
echo   1. Ship %DIST_DIR%\%APP_NAME%.exe
echo   2. Optionally ship %DIST_DIR%\pagePerformance-addon.zip
echo      -^> extract into target addons\ so path is addons\pagePerformance\manifest.json
echo   3. Target PC needs Edge or Chrome installed ^(ALM browser login^)
echo   4. First launch auto-creates config\ logs\ MessageBody\ data\
echo.
echo Tip: build_exe.bat --with-perf-addon   ^|  BUILD_PERF_ADDON=1
echo      build_exe.bat --with-test-mgmt    ^|  INCLUDE_TEST_MGMT=1
echo      build_exe.bat --force-icon
echo.
pause
exit /b 0
