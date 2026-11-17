@echo off
setlocal
title Montava - Nihad
echo Montava Preview - Nihad
where python >nul 2>&1
if errorlevel 1 (
  echo Python is required. Read INSTALL-AR.md first.
  pause
  exit /b 1
)
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo FFmpeg is required. Read INSTALL-AR.md first.
  pause
  exit /b 1
)
powershell.exe -NoProfile -File "%~dp0Install.ps1" -SkipCleanup -SkipFFmpeg -SkipWhisper
set "montavaExit=%errorlevel%"
if not "%montavaExit%"=="0" echo Installation failed. Retain the error message and read INSTALL-AR.md.
pause
exit /b %montavaExit%
