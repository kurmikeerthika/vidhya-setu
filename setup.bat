@echo off
setlocal
cd /d "%~dp0"
title StudyMate Offline - Setup
echo.
echo  StudyMate Offline - setup
echo  -------------------------
echo  Installs Python packages into a local .venv folder. It does NOT download AI models.
echo.

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto checkver
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto checkver
goto nopython

:checkver
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto nopython

if exist ".venv\Scripts\python.exe" goto runsetup
echo Creating Python virtual environment in .venv ...
%PY% -m venv .venv
if errorlevel 1 goto fail

:runsetup
".venv\Scripts\python.exe" scripts\setup.py %*
if errorlevel 1 goto fail
echo.
echo  Setup finished. Double-click start.bat to launch StudyMate.
echo.
pause
exit /b 0

:nopython
echo  [ERROR] Python 3.10 or newer was not found.
echo  Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
echo  then run setup.bat again.
echo.
pause
exit /b 1

:fail
echo.
echo  [ERROR] Setup did not finish. Read the messages above, fix the problem and run setup.bat again.
echo.
pause
exit /b 1
