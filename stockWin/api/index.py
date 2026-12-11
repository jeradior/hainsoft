"""Vercel Python 함수 진입점: /api/* 요청을 web/server.py의 Handler로 처리."""
import os
import sys

os.environ.setdefault("KSTOCK_CACHE", "/tmp/kstock")   # 서버리스는 /tmp만 쓰기 가능
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))

from server import Handler  # noqa: E402


class handler(Handler):
  pass
