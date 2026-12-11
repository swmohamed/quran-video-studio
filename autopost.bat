@echo off
REM One auto-post run: make the next Quran video and send it (approval) or post it (auto).
REM Usage: autopost.bat [run|login|status] [--dry-run]
setlocal
cd /d "%~dp0"
if exist autopost.env.bat call autopost.env.bat
cd backend
.venv\Scripts\python.exe -m autopost %*
endlocal
