@echo off
rem Starts the Nightsky Camera Planner and opens it in the default browser.
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (set PY=python) else (set PY=py)
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start "" http://127.0.0.1:8765"
%PY% -m nightsky_tool
pause
