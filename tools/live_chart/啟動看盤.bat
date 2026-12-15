@echo off
cd /d "%~dp0\..\.."
python tools\live_chart\server.py
if errorlevel 1 py tools\live_chart\server.py
pause
