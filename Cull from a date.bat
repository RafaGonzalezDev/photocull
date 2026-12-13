@echo off
title PhotoCull - cull from a date
cd /d "%~dp0"
set "PATH=%APPDATA%\npm;%ProgramFiles%\nodejs;%PATH%"
echo Culls every photo on the SD card taken on or after the date you type.
echo.
set /p FROMDATE=First day to cull (YYYY-MM-DD, e.g. 2026-03-29): 
".venv\Scripts\python.exe" cull.py go --from %FROMDATE%
pause
