@echo off
rem Starts the Avlokan panel. Sets everything up the first time.
cd /d "%~dp0"
title Avlokan
if not exist ".venv\Scripts\python.exe" (
  echo Setting up. This happens once and can take a few minutes...
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo Python was not found. Install it from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)
echo Checking the libraries...
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check --timeout 60 --retries 5 -r requirements.txt
if errorlevel 1 (
  echo.
  echo Some libraries could not be installed. Check the internet connection and disk space, then run this again.
  pause
  exit /b 1
)
echo Opening Avlokan. It keeps running after this window closes; use "Close Avlokan" on the page to stop it.
".venv\Scripts\python.exe" scripts\panel.py --background
if errorlevel 1 (
  echo.
  echo Avlokan did not start. The message above says why.
  pause
  exit /b 1
)
