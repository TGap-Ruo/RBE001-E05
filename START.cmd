@echo off
chcp 65001 >nul
cd /d "%~dp0"
"runtime\python.exe" -X utf8 "launch.py" %*
set "RBE_EXIT=%ERRORLEVEL%"
pause
exit /b %RBE_EXIT%
