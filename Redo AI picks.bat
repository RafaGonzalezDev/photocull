@echo off
title PhotoCull - redo AI picks
cd /d "%~dp0"
set "PATH=%APPDATA%\npm;%ProgramFiles%\nodejs;%PATH%"
".venv\Scripts\python.exe" cull.py rejudge latest
pause
