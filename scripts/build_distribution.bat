@echo off
cd /d "%~dp0\.."
echo ========================================================
echo   Antigravity Launcher - Automated Packaging Engine
echo ========================================================
python "%~dp0build_distribution.py" %*
if %errorlevel% neq 0 (
    echo [ERROR] Packaging failed with exit code %errorlevel%.
    pause
    exit /b %errorlevel%
)
echo [SUCCESS] Packaging finished successfully.
