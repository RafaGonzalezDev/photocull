@echo off
title PhotoCull
cd /d "%~dp0"
set "PATH=%APPDATA%\npm;%ProgramFiles%\nodejs;%LOCALAPPDATA%\Programs\Python\Launcher;%PATH%"

rem --- First time only: Python for the workflow
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Python, first time only...
  where py >nul 2>nul || winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  py -3 -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto :fail
)

rem --- First time only: the Codex command that does the AI picking
where codex >nul 2>nul || (
  echo Installing Codex, first time only. Windows may ask for permission.
  where npm >nul 2>nul || winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
  call npm install -g @openai/codex || goto :fail
)

rem --- First time only: sign in with your ChatGPT account
if not exist ".signed_in" (
  echo.
  echo Sign in with your ChatGPT account in the browser window that opens.
  call codex login || goto :fail
  echo ok> .signed_in
)

".venv\Scripts\python.exe" cull.py go %*
echo.
pause
exit /b 0

:fail
echo.
echo Setup stopped. Take a screenshot of this window and send it to Claude.
pause
exit /b 1
