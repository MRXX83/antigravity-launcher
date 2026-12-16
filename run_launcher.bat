@echo off
cd /d "%~dp0"

if exist "%~dp0Antigravity Launcher.exe" (
    start "" "%~dp0Antigravity Launcher.exe"
    exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel% equ 0 (
    start "" pythonw "%~dp0launcher.py"
    exit /b 0
)

where python >nul 2>nul
if %errorlevel% equ 0 (
    start "" python "%~dp0launcher.py"
    exit /b 0
)

echo [ERROR] Neither 'Antigravity Launcher.exe' nor Python was found on this system.
pause
