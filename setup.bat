@echo off
cd /d "%~dp0"
python --version >nul 2>&1 || (echo Python not found. Install from python.org and check "Add to PATH". & pause & exit /b 1)
python -m pip install --upgrade -r requirements.txt || (echo Dependency install failed. & pause & exit /b 1)
where ffmpeg >nul 2>&1 || winget install -e --id Gyan.FFmpeg
where deno >nul 2>&1 || winget install -e --id DenoLand.Deno
echo.
echo Setup complete. Close this window and run run_web.bat.
pause
