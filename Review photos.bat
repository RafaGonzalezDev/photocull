@echo off
title PhotoCull review
cd /d "%~dp0"
".venv\Scripts\python.exe" cull.py review latest
pause
