@echo off
setlocal
cd /d "%~dp0"
if exist "XiaoYRobot_Portable.exe" (
  start "" "XiaoYRobot_Portable.exe"
  exit /b 0
)
if exist "XiaoYRobot\XiaoYRobot.exe" (
  start "" "XiaoYRobot\XiaoYRobot.exe"
  exit /b 0
)
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" "app.py"
  exit /b 0
)
echo Python environment not found. Run setup_windows.ps1 first.
pause
