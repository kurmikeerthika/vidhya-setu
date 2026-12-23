@echo off
setlocal
cd /d "%~dp0"
title StudyMate Offline
if exist ".venv\Scripts\python.exe" goto run
echo  The virtual environment is missing. Run setup.bat first.
pause
exit /b 1

:run
".venv\Scripts\python.exe" scripts\run.py %*
if errorlevel 1 pause
exit /b 0
