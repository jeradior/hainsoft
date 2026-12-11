@echo off
rem stockWin 웹서비스 실행 (Windows). 브라우저에서 http://127.0.0.1:8000 접속
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
start "" http://127.0.0.1:8000
python web\server.py
pause
