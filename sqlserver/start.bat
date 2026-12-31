@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt || goto :end
py ui.py
:end
pause
