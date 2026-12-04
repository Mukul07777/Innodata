@echo off
rem Starts the Tugboat web app on Tugboat's real run data. Double-click this file, or run it from a terminal.
rem It installs the packages when they are missing or out of date, then opens the app in your browser.

setlocal
title Tugboat web app
cd /d "%~dp0tugboat-ui" || goto fail

where node >nul 2>nul
if errorlevel 1 (
  echo Node.js is not installed. Install Node.js 20 or later from https://nodejs.org, then run this file again.
  goto fail
)

rem Install when node_modules is missing or older than package-lock.json.
node -e "const fs=require('fs'),t=p=>fs.statSync(p).mtimeMs;process.exit(t('package-lock.json')>t('node_modules/.package-lock.json')?1:0)" 2>nul
if errorlevel 1 (
  echo Installing packages. The first time takes about a minute.
  call npm install
  if errorlevel 1 goto fail
)

echo.
echo Starting the app. It opens in your browser, usually at http://localhost:5173
echo To stop it, close this window or press Ctrl+C.
echo.
where uv >nul 2>nul
if errorlevel 1 (
  echo uv is not installed, so the app shows its sample run. Install uv to see Tugboat's real runs.
  call npm run dev
) else (
  rem The app reads Tugboat's real run log through a small local server started alongside it.
  cd /d "%~dp0" || goto fail
  call uv run python -m tugboat ui --dev
)

echo.
echo The app has stopped. Press any key to close this window.
pause >nul
exit /b 0

:fail
echo.
echo The app could not start. Read the message above, then press any key to close this window.
pause >nul
exit /b 1
