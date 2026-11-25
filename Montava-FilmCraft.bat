@echo off
setlocal
set "PYTHONUTF8=1"
set "PATH=%~dp0runtime\python;%~dp0runtime\ffmpeg\bin;%PATH%"
set "OPENCUT_FFMPEG_DIR=%~dp0runtime\ffmpeg\bin"
title Montava for FilmCraft
if "%~1"=="" (
    "%~dp0runtime\python\python.exe" "%~dp0Montava-Captions.py"
    exit /b
)
"%~dp0runtime\python\python.exe" "%~dp0Montava-FilmCraft.py" %*
set "montavaExit=%errorlevel%"
pause
exit /b %montavaExit%
