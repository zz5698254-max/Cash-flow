@echo off
rem Restart live board: stop old live_server.py, git pull, start new one. Desktop shortcut points here.
title live_server
cd /d "%~dp0.."
echo [1/3] Stopping old live_server.py ...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%%'\" | Where-Object { $_.CommandLine -like '*live_server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; Write-Host ('  stopped PID ' + $_.ProcessId) }"
echo [2/3] git pull ...
set GIT_TERMINAL_PROMPT=0
git pull --ff-only
if errorlevel 1 echo   git pull failed - starting with the current files anyway.
echo [3/3] Starting live_server.py (close this window to stop it) ...
python tools\live_server.py
echo.
echo live_server.py stopped. Take a screenshot of any error above.
pause
