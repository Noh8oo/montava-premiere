@echo off
setlocal
set "PYTHONUTF8=1"
title Remove Montava
"%~dp0runtime\python\python.exe" "%~dp0Setup-Montava.py" --remove
set "montavaExit=%errorlevel%"
pause
exit /b %montavaExit%
