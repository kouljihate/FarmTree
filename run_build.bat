@echo off
set JAVA_HOME=C:\Users\koul\java\17.0.13+11
cd /d D:\Projects\opencode\FarmTree
echo Starting APK build (this may take 15-60 minutes)...
start /min python build_apk_android15.py > build_log.txt 2>&1
echo Build launched in background. Monitor progress in build_log.txt