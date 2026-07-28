@echo off
setlocal
echo [INFO] Refreshing Windows icon cache (Explorer will restart briefly)...
ie4uinit.exe -show >nul 2>&1
ie4uinit.exe -ClearIconCache >nul 2>&1
taskkill /f /im explorer.exe >nul 2>&1
start explorer.exe
echo [OK] Icon cache refresh requested.
exit /b 0
