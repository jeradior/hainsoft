#!/usr/bin/env python3
"""stockWin 웹서비스: KOSPI/KOSDAQ 일별 시세 조회 (표준 라이브러리만 사용).

실행:  python3 stockWin/web/server.py            (기본 http://127.0.0.1:8000)
       STOCKWIN_HOST=0.0.0.0 STOCKWIN_PORT=8080 python3 stockWin/web/server.py

API (GET, JSON):
  /api/ohlc?stock=삼성전자&date=2026-12-10
  /api/ohlc?stock=005930&days=20[&raw=1][&sources=naver,daum]
  /api/ohlc?stock=005930&from=2026-12-01&to=2026-12-10
  /api/compare?stock=035720&days=10          소스 간 교차검증
  /api/search?q=삼성                         종목 자동완성
  /api/health
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import kstock  # noqa: E402

STATIC = os.path.join(HERE, "static")
TTL_TODAY = int(os.environ.get("STOCKWIN_TTL_TODAY", "10"))     # 오늘(장중) 포함 시: 거의 실시간
TTL_PAST = int(os.environ.get("STOCKWIN_TTL_PAST", "3600"))     # 과거 확정 데이터


class TTLCache:
    def __init__(self, max_items=2000):
        self._d, self._lock, self._max = {}, threading.Lock(), max_items

    def get(self, key):
        with self._lock:
            v = self._d.get(key)
            if v and v[0] > time.time():
                return v[1]
            self._d.pop(key, None)
            return None

    def put(self, key, value, ttl):
        with self._lock:
            if len(self._d) >= self._max:
                now = time.time()
                for k in [k for k, v in self._d.items() if v[0] <= now] or list(self._d)[: self._max // 10]:
                    self._d.pop(k, None)
            self._d[key] = (time.time() + ttl, value)


CACHE = TTLCache()


def _ttl_for(params) -> int:
    end = params.get("to") or params.get("date")
    try:
        if end and kstock._d(end) < dt.date.today():
            return TTL_PAST
    except ValueError:
        pass
    return TTL_TODAY


def _truthy(v):
    return str(v).lower() in ("1", "true", "y", "yes", "on")


def api_ohlc(p, compare=False):
    stock = (p.get("stock") or "").strip()
    if not stock:
        raise kstock.QueryError("stock 파라미터가 필요합니다 (종목코드 또는 종목명)")
    key = ("cmp" if compare else "ohlc", stock, p.get("date"), p.get("days"), p.get("from"),
           p.get("to"), p.get("sources"), _truthy(p.get("raw")))
    hit = CACHE.get(key)
    if hit:
        return {**hit, "cached": True}
    r = kstock.query(stock, date=p.get("date") or None, days=p.get("days") or None,
                     start=p.get("from") or None, end=p.get("to") or None,
                     sources=p.get("sources") or None, raw=_truthy(p.get("raw")),
                     do_compare=compare)
    CACHE.put(key, r, _ttl_for(p))
    return {**r, "cached": False}


def api_search(p):
    q = (p.get("q") or "").strip()
    if not q:
        return {"items": []}
    key = ("search", q)
    hit = CACHE.get(key)
    if hit is None:
        hit = {"items": kstock.search_stocks(q)}
        CACHE.put(key, hit, 86400)
    return hit


class Handler(BaseHTTPRequestHandler):
    server_version = "stockWin/1.0"

    def log_request(self, code="-", size="-"):  # 기본 접근 로그 대신 아래 소요시간 로그 사용
        pass

    def log_message(self, fmt, *args):  # 간결한 접근 로그
        sys.stderr.write(f"[{self.log_date_time_string()}] {self.address_string()} {fmt % args}\n")

    def _send(self, status, body: bytes, ctype, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                   {"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"})

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        p = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        t0 = time.perf_counter()
        try:
            if u.path == "/api/ohlc":
                return self._json(200, api_ohlc(p))
            if u.path == "/api/compare":
                return self._json(200, api_ohlc(p, compare=True))
            if u.path == "/api/search":
                return self._json(200, api_search(p))
            if u.path == "/api/health":
                return self._json(200, {"ok": True, "sources": kstock.available_sources()})
            if u.path in ("/", "/index.html"):
                with open(os.path.join(STATIC, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8", {"Cache-Control": "no-cache"})
            return self._json(404, {"error": "없는 경로입니다"})
        except kstock.QueryError as e:
            return self._json(e.status, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"error": f"서버 오류: {type(e).__name__}: {e}"})
        finally:
            self.log_message("%s %.0fms", u.path, (time.perf_counter() - t0) * 1000)


def main():
    host = os.environ.get("STOCKWIN_HOST", "127.0.0.1")
    port = int(os.environ.get("STOCKWIN_PORT", "8000"))
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    print(f"stockWin 웹서비스 실행 중: http://{host}:{port}  (종료: Ctrl+C)", file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
