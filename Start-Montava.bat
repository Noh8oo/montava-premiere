@echo off
setlocal
set "PYTHONUTF8=1"
title Montava - Nihad
set "PATH=%~dp0runtime\python;%~dp0runtime\ffmpeg\bin;%PATH%"
set "OPENCUT_FFMPEG_DIR=%~dp0runtime\ffmpeg\bin"
"%~dp0runtime\python\python.exe" -m opencut.server
set "montavaExit=%errorlevel%"
pause
exit /b %montavaExit%
