@echo off
cd /d "%~dp0"
if exist "%~dp0agent.exe" (
  start "" "%~dp0agent.exe" --workspace "%~dp0."
  exit /b
)
where py >nul 2>nul
if errorlevel 1 (
  python app.py
) else (
  py -3 app.py
)
if errorlevel 1 pause
