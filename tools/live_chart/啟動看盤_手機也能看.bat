@echo off
cd /d "%~dp0\..\.."
where python >nul 2>nul && (python tools\live_chart\server.py --lan) || (py -3 tools\live_chart\server.py --lan)
pause
