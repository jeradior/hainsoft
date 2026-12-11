#!/usr/bin/env python3
"""KOSPI/KOSDAQ 종목 일별 시가/고가/저가/종가 조회 (다중 소스 경쟁 조회).

여러 소스에 동시에 요청을 보내고 가장 먼저 유효한 응답을 준 소스의 결과를 쓴다.
표준 라이브러리만 사용한다.

소스 (기본 우선순위/경쟁 대상):
  naver    : api.finance.naver.com siseJson  (키 불필요, 기간 지정)
  daum     : finance.daum.net 차트 API       (키 불필요, Kakao 운영)
  naverx   : fchart.stock.naver.com XML      (키 불필요, 개수 기반 백업)
  kis      : 한국투자증권 Open API            (KIS_APP_KEY / KIS_APP_SECRET 필요)
  kiwoom   : 키움 REST API                    (KIWOOM_APP_KEY / KIWOOM_SECRET_KEY 필요)
미래에셋·카카오페이증권은 공개 REST 시세 API가 없어 제외(카카오 계열 시세는 daum 소스).

예)
  kstock.py 005930 --date 2026-12-10
  kstock.py 삼성전자 --from 2026-12-01 --to 2026-12-10 --format json
  kstock.py 035720 --days 20 --compare        # 전 소스 교차검증
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
TIMEOUT = float(os.environ.get("KSTOCK_TIMEOUT", "5"))
CACHE_DIR = os.path.expanduser(os.environ.get("KSTOCK_CACHE", "~/.cache/kstock"))


@dataclass
class Bar:
    date: str          # YYYY-MM-DD
    open: int
    high: int
    low: int
    close: int
    volume: int


class SourceError(Exception):
    pass


# ---------------------------------------------------------------- HTTP utils
def _http(url, *, method="GET", headers=None, body=None, timeout=TIMEOUT) -> bytes:
    h = {"User-Agent": UA, "Accept": "*/*"}
    h.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _decode(raw: bytes) -> str:
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _num(v) -> int:
    """'+53,800' / '-1200' / 53800.0 -> 53800 (증권사 API의 부호·콤마 제거)."""
    if v is None or v == "":
        return 0
    if isinstance(v, (int, float)):
        return abs(int(v))
    s = str(v).replace(",", "").strip().lstrip("+-")
    return abs(int(float(s))) if s else 0


def _ymd(s: str) -> str:
    s = re.sub(r"[^0-9]", "", str(s))[:8]
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"


def _bdays_hint(start: dt.date) -> int:
    """오늘까지 거래일 수 근사치(개수 기반 API용)."""
    days = (dt.date.today() - start).days + 1
    return max(10, int(days * 5 / 7) + 10)


# ----------------------------------------------------------- parsers (순수함수)
def parse_naver_sise(text: str) -> list[Bar]:
    # [['날짜','시가','고가','저가','종가','거래량','외국인소진율'], ["20261201", ...], ...]
    rows = json.loads(text.strip().replace("'", '"'))
    out = []
    for r in rows[1:]:
        if len(r) < 6:
            continue
        out.append(Bar(_ymd(r[0]), _num(r[1]), _num(r[2]), _num(r[3]), _num(r[4]), _num(r[5])))
    return out


def parse_naver_fchart(text: str) -> list[Bar]:
    # <item data="20261201|53500|54000|52900|53800|12345678" />
    root = ET.fromstring(text)
    out = []
    for it in root.iter("item"):
        p = it.get("data", "").split("|")
        if len(p) >= 6:
            out.append(Bar(_ymd(p[0]), _num(p[1]), _num(p[2]), _num(p[3]), _num(p[4]), _num(p[5])))
    return out


def parse_daum(obj: dict) -> list[Bar]:
    out = []
    for r in obj.get("data", []):
        d = r.get("tradeDate") or r.get("date") or r.get("candleDateTime")
        out.append(Bar(_ymd(d), _num(r.get("openingPrice")), _num(r.get("highPrice")),
                       _num(r.get("lowPrice")), _num(r.get("tradePrice")),
                       _num(r.get("candleAccTradeVolume") or r.get("accTradeVolume"))))
    return out


def parse_kis(obj: dict) -> list[Bar]:
    if obj.get("rt_cd") not in (None, "0"):
        raise SourceError(f"KIS {obj.get('msg_cd')}: {obj.get('msg1')}")
    out = []
    for r in obj.get("output2") or []:
        if not r.get("stck_bsop_date"):
            continue
        out.append(Bar(_ymd(r["stck_bsop_date"]), _num(r.get("stck_oprc")), _num(r.get("stck_hgpr")),
                       _num(r.get("stck_lwpr")), _num(r.get("stck_clpr")), _num(r.get("acml_vol"))))
    return out


def parse_kiwoom(obj: dict) -> list[Bar]:
    if str(obj.get("return_code", "0")) != "0":
        raise SourceError(f"Kiwoom {obj.get('return_code')}: {obj.get('return_msg')}")
    out = []
    for r in obj.get("stk_dt_pole_chart_qry") or []:
        if not r.get("dt"):
            continue
        out.append(Bar(_ymd(r["dt"]), _num(r.get("open_pric")), _num(r.get("high_pric")),
                       _num(r.get("low_pric")), _num(r.get("cur_prc")), _num(r.get("trde_qty"))))
    return out


# ----------------------------------------------------------------- fetchers
# 모든 fetcher 시그니처: (code: str, start: date, end: date, adjusted: bool) -> list[Bar]

def fetch_naver(code, start, end, adjusted):
    q = urllib.parse.urlencode({"symbol": code, "requestType": 1, "timeframe": "day",
                                "startTime": start.strftime("%Y%m%d"),
                                "endTime": end.strftime("%Y%m%d")})
    return parse_naver_sise(_decode(_http(f"https://api.finance.naver.com/siseJson.naver?{q}")))


def fetch_naverx(code, start, end, adjusted):
    q = urllib.parse.urlencode({"symbol": code, "timeframe": "day",
                                "count": _bdays_hint(start), "requestType": 0})
    return parse_naver_fchart(_decode(_http(f"https://fchart.stock.naver.com/sise.nhn?{q}")))


def fetch_daum(code, start, end, adjusted):
    sym = f"A{code}"
    q = urllib.parse.urlencode({"limit": min(_bdays_hint(start), 3000),
                                "adjusted": "true" if adjusted else "false"})
    raw = _http(f"https://finance.daum.net/api/charts/{sym}/days?{q}",
                headers={"Referer": f"https://finance.daum.net/quotes/{sym}",
                         "Accept": "application/json"})
    return parse_daum(json.loads(_decode(raw)))


def _cached_token(name: str, issue):
    """토큰 파일 캐시 (KIS는 1분 1회 발급 제한이 있어 필수)."""
    path = os.path.join(CACHE_DIR, f"{name}_token.json")
    try:
        with open(path) as f:
            c = json.load(f)
        if c["expires_at"] > time.time() + 60:
            return c["token"]
    except (OSError, ValueError, KeyError):
        pass
    token, ttl = issue()
    try:  # 읽기 전용 환경(서버리스 등)에서도 조회는 계속
        os.makedirs(CACHE_DIR, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"token": token, "expires_at": time.time() + ttl}, f)
    except OSError:
        pass
    return token


def fetch_kis(code, start, end, adjusted):
    key, sec = os.environ.get("KIS_APP_KEY"), os.environ.get("KIS_APP_SECRET")
    if not (key and sec):
        raise SourceError("KIS_APP_KEY/KIS_APP_SECRET 미설정")
    base = os.environ.get("KIS_BASE_URL", "https://openapi.koreainvestment.com:9443")

    def issue():
        r = json.loads(_http(f"{base}/oauth2/tokenP", method="POST",
                             headers={"Content-Type": "application/json"},
                             body={"grant_type": "client_credentials", "appkey": key, "appsecret": sec}))
        return r["access_token"], int(r.get("expires_in", 86400))

    token = _cached_token("kis", issue)
    out, cur_end = [], end
    while cur_end >= start:          # 1회 최대 100건 → 구간 분할
        q = urllib.parse.urlencode({
            "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code,
            "FID_INPUT_DATE_1": start.strftime("%Y%m%d"),
            "FID_INPUT_DATE_2": cur_end.strftime("%Y%m%d"),
            "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "0" if adjusted else "1"})
        raw = _http(f"{base}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice?{q}",
                    headers={"authorization": f"Bearer {token}", "appkey": key, "appsecret": sec,
                             "tr_id": "FHKST03010100", "custtype": "P",
                             "Content-Type": "application/json; charset=utf-8"})
        bars = parse_kis(json.loads(_decode(raw)))
        if not bars:
            break
        out.extend(bars)
        oldest = min(dt.date.fromisoformat(b.date) for b in bars)
        if len(bars) < 100 or oldest <= start:
            break
        cur_end = oldest - dt.timedelta(days=1)
    return out


def fetch_kiwoom(code, start, end, adjusted):
    key, sec = os.environ.get("KIWOOM_APP_KEY"), os.environ.get("KIWOOM_SECRET_KEY")
    if not (key and sec):
        raise SourceError("KIWOOM_APP_KEY/KIWOOM_SECRET_KEY 미설정")
    base = os.environ.get("KIWOOM_BASE_URL", "https://api.kiwoom.com")

    def issue():
        r = json.loads(_http(f"{base}/oauth2/token", method="POST",
                             headers={"Content-Type": "application/json;charset=UTF-8"},
                             body={"grant_type": "client_credentials", "appkey": key, "secretkey": sec}))
        if not r.get("token"):
            raise SourceError(f"Kiwoom 토큰 실패: {r.get('return_msg')}")
        exp = r.get("expires_dt")  # YYYYMMDDHHMMSS
        ttl = (dt.datetime.strptime(exp, "%Y%m%d%H%M%S") - dt.datetime.now()).total_seconds() if exp else 3600
        return r["token"], max(60, int(ttl))

    token = _cached_token("kiwoom", issue)
    raw = _http(f"{base}/api/dostk/chart", method="POST",
                headers={"api-id": "ka10081", "authorization": f"Bearer {token}",
                         "Content-Type": "application/json;charset=UTF-8"},
                body={"stk_cd": code, "base_dt": end.strftime("%Y%m%d"),
                      "upd_stkpc_tp": "1" if adjusted else "0"})
    return parse_kiwoom(json.loads(_decode(raw)))


SOURCES = {
    "naver": fetch_naver,
    "daum": fetch_daum,
    "naverx": fetch_naverx,
    "kis": fetch_kis,
    "kiwoom": fetch_kiwoom,
}
RAW_CAPABLE = {"daum", "kis", "kiwoom"}  # 네이버는 수정주가만 제공
KEYED = {"kis": ("KIS_APP_KEY", "KIS_APP_SECRET"), "kiwoom": ("KIWOOM_APP_KEY", "KIWOOM_SECRET_KEY")}


def available_sources(requested=None, raw=False):
    names = requested or list(SOURCES)
    names = [n for n in names if n not in KEYED or all(os.environ.get(k) for k in KEYED[n])]
    return [n for n in names if n in RAW_CAPABLE] if raw else names


# --------------------------------------------------------- 종목명 → 코드 해석
def search_stocks(q: str, limit: int = 10) -> list[dict]:
    """네이버 자동완성. KOSPI/KOSDAQ 종목만 [{code,name,market}]."""
    url = "https://ac.stock.naver.com/ac?" + urllib.parse.urlencode({"q": q.strip(), "target": "stock"})
    items = json.loads(_decode(_http(url, timeout=min(TIMEOUT, 3)))).get("items", [])
    out = [{"code": i.get("code"), "name": i.get("name"), "market": (i.get("typeCode") or "").upper()}
           for i in items if (i.get("typeCode") or "").upper() in ("KOSPI", "KOSDAQ")]
    return out[:limit]


def resolve_code(query: str) -> tuple[str, str, str]:
    """(code, name, market). 6자리 코드면 그대로, 아니면 네이버 자동완성."""
    q = query.strip()
    is_code = bool(re.fullmatch(r"[0-9A-Z]{6}", q.upper()) and re.search(r"\d", q))
    if is_code:
        q = q.upper()
    cache_path = os.path.join(CACHE_DIR, "codes.json")
    try:
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    if q in cache:
        return tuple(cache[q])
    url = "https://ac.stock.naver.com/ac?" + urllib.parse.urlencode({"q": q, "target": "stock"})
    try:
        items = json.loads(_decode(_http(url, timeout=min(TIMEOUT, 3)))).get("items", [])
    except Exception:  # noqa: BLE001 - 코드 입력이면 종목명 없이 진행
        if is_code:
            return q, "", ""
        raise
    if is_code:
        items = [i for i in items if i.get("code") == q]
        if not items:
            return q, "", ""
    items = [i for i in items if (i.get("typeCode") or "").upper() in ("KOSPI", "KOSDAQ")] or items
    if not items:
        raise SourceError(f"종목을 찾지 못함: {q}")
    exact = [i for i in items if i.get("name") == q]
    i = (exact or items)[0]
    hit = (i["code"], i.get("name", ""), i.get("typeCode", ""))
    cache[q] = hit
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except OSError:
        pass
    return hit


# ------------------------------------------------------------ race / compare
def _clip(bars, start, end):
    s, e = start.isoformat(), end.isoformat()
    uniq = {b.date: b for b in bars if s <= b.date <= e}
    return [uniq[d] for d in sorted(uniq)]


def _run(name, code, start, end, adjusted):
    t0 = time.perf_counter()
    bars = SOURCES[name](code, start, end, adjusted)
    return name, _clip(bars, start, end), (time.perf_counter() - t0) * 1000


def race(code, start, end, sources, adjusted=True):
    """동시 요청 → 첫 유효 응답 반환. (source, bars, ms, errors)"""
    errors = {}
    ex = cf.ThreadPoolExecutor(max_workers=len(sources))
    futs = {ex.submit(_run, n, code, start, end, adjusted): n for n in sources}
    try:
        for f in cf.as_completed(futs, timeout=TIMEOUT * 3):
            n = futs[f]
            try:
                name, bars, ms = f.result()
            except Exception as e:  # noqa: BLE001 - 소스별 실패는 기록 후 다음 소스
                errors[n] = f"{type(e).__name__}: {e}"
                continue
            if bars:
                return name, bars, ms, errors
            errors[n] = "빈 응답(해당 기간 데이터 없음)"
    except cf.TimeoutError:
        errors["_"] = "전체 타임아웃"
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return None, [], 0.0, errors


def compare(code, start, end, sources, adjusted=True):
    """모든 소스 결과 수집 + 날짜별 불일치 검출."""
    results, errors, lat = {}, {}, {}
    with cf.ThreadPoolExecutor(max_workers=len(sources)) as ex:
        futs = {ex.submit(_run, n, code, start, end, adjusted): n for n in sources}
        for f in cf.as_completed(futs):
            n = futs[f]
            try:
                _, bars, ms = f.result()
                results[n], lat[n] = {b.date: b for b in bars}, round(ms)
            except Exception as e:  # noqa: BLE001
                errors[n] = f"{type(e).__name__}: {e}"
    diffs = []
    for d in sorted({d for r in results.values() for d in r}):
        vals = {n: r[d] for n, r in results.items() if d in r}
        for fld in ("open", "high", "low", "close"):
            if len({getattr(b, fld) for b in vals.values()}) > 1:
                diffs.append({"date": d, "field": fld, **{n: getattr(b, fld) for n, b in vals.items()}})
    return results, lat, errors, diffs


# ------------------------------------------------------------- 재사용 API
class QueryError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def plan_range(date=None, days=None, start=None, end=None, today=None):
    """(start, end, single) 계산. 날짜 인자는 'YYYY-MM-DD' 또는 'YYYYMMDD'."""
    today = today or dt.date.today()
    try:
        end_d = _d(end) if end else today
        if date:
            single = _d(date)
            return single - dt.timedelta(days=14), single, single
        if days:
            return end_d - dt.timedelta(days=int(int(days) * 7 / 5) + 14), end_d, None
        start_d = _d(start) if start else end_d - dt.timedelta(days=30)
    except ValueError as e:
        raise QueryError(f"날짜 형식 오류: {e}") from e
    if start_d > end_d:
        raise QueryError("시작일이 종료일보다 늦습니다")
    return start_d, end_d, None


def query(stock, date=None, days=None, start=None, end=None, sources=None,
          raw=False, do_compare=False):
    """CLI·웹 공용 조회. dict 반환, 실패 시 QueryError."""
    if days is not None:
        days = int(days)
        if not 1 <= days <= 2000:
            raise QueryError("days는 1~2000")
    s, e, single = plan_range(date, days, start, end)
    req = [x for x in sources.split(",") if x] if isinstance(sources, str) else sources
    unknown = [x for x in (req or []) if x not in SOURCES]
    srcs = available_sources(req, raw=raw)
    if unknown or not srcs:
        raise QueryError(f"사용 가능한 소스 없음/알 수 없는 소스: {unknown}"
                         + (" (원주가는 daum/kis/kiwoom만 지원)" if raw else ""))
    try:
        code, name, market = resolve_code(stock)
    except Exception as ex:  # noqa: BLE001
        raise QueryError(f"종목코드 해석 실패: {ex}", 404) from ex
    adjusted = not raw
    base = {"code": code, "name": name, "market": market, "adjusted": adjusted}

    if do_compare:
        if single:
            s = e = single
        results, lat, errors, diffs = compare(code, s, e, srcs, adjusted)
        if days:
            keep = set(sorted({d for r in results.values() for d in r})[-days:])
            results = {n: {d: b for d, b in r.items() if d in keep} for n, r in results.items()}
            diffs = [x for x in diffs if x["date"] in keep]
        if not results:
            raise QueryError("모든 소스 실패: " + "; ".join(f"{k}={v}" for k, v in errors.items()), 502)
        return {**base, "latency_ms": lat, "rows": {n: len(r) for n, r in results.items()},
                "errors": errors, "mismatches": diffs}

    src, bars, ms, errors = race(code, s, e, srcs, adjusted)
    if not bars:
        raise QueryError("모든 소스 실패: " + "; ".join(f"{k}={v}" for k, v in errors.items()), 502)
    note, prev_close = "", None
    if single:
        exact = [b for b in bars if b.date == single.isoformat()]
        if not exact:
            note = f"{single} 휴장/데이터없음 → 직전 거래일 {bars[-1].date}"
        idx = bars.index((exact or bars[-1:])[0])
        prev_close = bars[idx - 1].close if idx > 0 else None
        bars = bars[idx:idx + 1]
    elif days:
        prev_close = bars[-days - 1].close if len(bars) > days else None
        bars = bars[-days:]
    return {**base, "source": src, "latency_ms": round(ms), "note": note, "prev_close": prev_close,
            "errors": errors, "bars": [asdict(b) for b in bars]}


# ---------------------------------------------------------------------- CLI
def _render(bars, fmt, meta):
    if fmt == "json":
        return json.dumps({**meta, "bars": [asdict(b) for b in bars]}, ensure_ascii=False, indent=2)
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["date", "open", "high", "low", "close", "volume"])
        for b in bars:
            w.writerow([b.date, b.open, b.high, b.low, b.close, b.volume])
        return buf.getvalue().rstrip()
    lines = [f"{'일자':<10} {'시가':>10} {'고가':>10} {'저가':>10} {'종가':>10} {'거래량':>14}"]
    for b in bars:
        lines.append(f"{b.date:<10} {b.open:>10,} {b.high:>10,} {b.low:>10,} {b.close:>10,} {b.volume:>14,}")
    return "\n".join(lines)


def _d(s):
    return dt.date.fromisoformat(_ymd(s))


def main(argv=None):
    p = argparse.ArgumentParser(description="KOSPI/KOSDAQ 일별 시세 (다중 소스 최속 조회)")
    p.add_argument("stock", help="종목코드(005930) 또는 종목명(삼성전자)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--date", help="단일 일자 (휴장일이면 직전 거래일)")
    g.add_argument("--days", type=int, help="최근 N 거래일")
    p.add_argument("--from", dest="start", help="시작일 YYYY-MM-DD")
    p.add_argument("--to", dest="end", help="종료일 YYYY-MM-DD (기본 오늘)")
    p.add_argument("--sources", help="쉼표 구분 소스 목록 (기본: 사용 가능 전부)")
    p.add_argument("--raw", action="store_true", help="수정주가 미적용 원주가 (daum/kis/kiwoom)")
    p.add_argument("--compare", action="store_true", help="전 소스 교차검증 모드")
    p.add_argument("--format", choices=["table", "json", "csv"], default="table")
    a = p.parse_args(argv)

    try:
        r = query(a.stock, date=a.date, days=a.days, start=a.start, end=a.end,
                  sources=a.sources, raw=a.raw, do_compare=a.compare)
    except QueryError as e:
        print(f"[오류] {e}", file=sys.stderr)
        return 2 if e.status < 500 else 1
    if a.compare:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0
    for n, e in r["errors"].items():
        print(f"[경고] {n}: {e}", file=sys.stderr)
    print(f"[{r['source']} {r['latency_ms']}ms] {r['code']} {r['name']} {r['market']} "
          f"{'수정주가' if r['adjusted'] else '원주가'} {r['note']}".rstrip(), file=sys.stderr)
    bars = [Bar(**b) for b in r["bars"]]
    meta = {k: v for k, v in r.items() if k not in ("bars", "errors")}
    print(_render(bars, a.format, meta))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)  # 늦게 도착하는 나머지 소스 스레드를 기다리지 않음
