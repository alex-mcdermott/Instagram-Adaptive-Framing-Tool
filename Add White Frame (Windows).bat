@echo off
setlocal
title Instagram Adaptive Framing Tool - White
cd /d "%~dp0"

rem Runs the tool from source. You can double-click this file, or drag photos
rem or folders onto it. The first run sets up a private Python environment.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo Python 3 is not installed.
    echo Download it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^),
    echo or download the ready-made app from the Releases page instead.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo First run: setting up, this takes a minute...
    %PY% -m venv .venv || goto :setup_failed
    ".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto :setup_failed
)

".venv\Scripts\python.exe" frame_white.py %*
exit /b %errorlevel%

:setup_failed
echo.
echo Setup failed. Check your internet connection and try again.
rmdir /s /q .venv 2>nul
pause
exit /b 1
