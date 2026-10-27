@echo off
set "ROOT=%~dp0"
cd /d "%ROOT%"
if exist "%ROOT%venv\Scripts\activate.bat" call "%ROOT%venv\Scripts\activate.bat"
echo Starting APK build (this may take 15-60 minutes)...
start /min cmd /c "python build_apk_android15.py > build_log.txt 2>&1"
echo Build launched in background. Monitor progress in build_log.txt
