@echo off
setlocal
set "PYTHONUTF8=1"
title Montava Setup
"%~dp0runtime\python\python.exe" "%~dp0Setup-Montava.py"
set "montavaExit=%errorlevel%"
pause
exit /b %montavaExit%
