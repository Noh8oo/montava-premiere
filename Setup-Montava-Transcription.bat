@echo off
setlocal
set "PYTHONUTF8=1"
title Montava Local Transcription Setup
echo Installing optional local transcription files (about 194 MB)...
"%~dp0runtime\python\python.exe" "%~dp0scripts\fetch_whisper_cpp_small.py" --dest "%~dp0runtime\whisper-cpp-small-q5"
set "montavaExit=%errorlevel%"
pause
exit /b %montavaExit%
