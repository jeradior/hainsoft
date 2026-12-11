#!/usr/bin/env sh
# stockWin 웹서비스 실행 (macOS/Linux). 외부 접속 허용: STOCKWIN_HOST=0.0.0.0 ./run_web.sh
cd "$(dirname "$0")" && exec python3 web/server.py
