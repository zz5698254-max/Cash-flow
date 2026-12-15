@echo off
cd /d "%~dp0\..\.."
where python >nul 2>nul && (python tools\live_chart\kgi_nq.py %*) || (py -3 tools\live_chart\kgi_nq.py %*)
pause
