# stockWin: KOSPI/KOSDAQ 종목 일별 시세 조회

네이버·다음(카카오)·한국투자증권·키움 API에 **동시에** 요청하고, 가장 먼저 유효한 응답을 쓴다(race).
Python 3.9+ 표준 라이브러리만 사용하므로 설치할 패키지가 없다.

![웹 화면](docs/screenshot_light.png)

## 1. 웹서비스

**운영 주소: https://stockwin-flame.vercel.app/** (Vercel Hobby, 서울 리전, `claude/peaceful-turing-7lju72` 브랜치 푸시 시 자동 재배포)

로컬 실행:

```bash
python3 stockWin/web/server.py        # http://127.0.0.1:8000
```
- Windows: `stockWin\run_web.bat` 더블클릭 (브라우저 자동 실행)
- 사내/외부 접속 허용: `STOCKWIN_HOST=0.0.0.0 STOCKWIN_PORT=8080 python3 stockWin/web/server.py`
- Docker: `docker build -t stockwin stockWin && docker run -p 8000:8000 stockwin`

화면 기능: 종목 자동완성, 최근 N거래일/기간/특정일 조회, 일봉 캔들+거래량 차트(마우스 오버 툴팁),
요약 카드(종가·등락률·기간 최고/최저가·응답 소스), 시세표, CSV 다운로드, 소스 교차검증, 다크모드,
URL 공유(`/?stock=삼성전자&days=60`).

### API (GET, JSON)
| 경로 | 예 |
|---|---|
| `/api/ohlc` | `?stock=삼성전자&date=2026-12-10` · `?stock=005930&days=20` · `?stock=005930&from=2026-12-01&to=2026-12-10` · `&raw=1` · `&sources=naver,daum` |
| `/api/compare` | `?stock=035720&days=10` (소스 간 시가/고가/저가/종가 불일치 검출) |
| `/api/search` | `?q=에코` (종목 자동완성) |
| `/api/health` | 사용 가능한 소스 목록 |

응답 캐시: 과거 구간 1시간(`STOCKWIN_TTL_PAST`), 오늘 포함 구간 30초(`STOCKWIN_TTL_TODAY`).

## 2. CLI

```bash
python3 stockWin/tools/kstock.py 삼성전자 --date 2026-12-10
python3 stockWin/tools/kstock.py 005930 --days 20 --format json
python3 stockWin/tools/kstock.py 247540 --from 2026-12-01 --to 2026-12-10 --compare
```

## 3. Claude 에이전트
저장소 루트 `.claude/agents/kr-stock-price.md`. Claude Code에서 "삼성전자 어제 종가"처럼 물으면 호출된다.

## 소스

| 소스 | 엔드포인트 | 인증 | 비고 |
|---|---|---|---|
| `naver` | api.finance.naver.com/siseJson.naver | 없음 | 기간 지정 |
| `daum` | finance.daum.net/api/charts | 없음(Referer) | 카카오 운영, 수정/원주가 선택 |
| `naverx` | fchart.stock.naver.com/sise.nhn | 없음 | 개수 기반 백업 |
| `kis` | 한국투자증권 Open API `FHKST03010100` | `KIS_APP_KEY`, `KIS_APP_SECRET` | 100건 단위 자동 분할, 토큰 캐시 |
| `kiwoom` | 키움 REST API `ka10081` | `KIWOOM_APP_KEY`, `KIWOOM_SECRET_KEY` | 토큰 캐시 |

미래에셋증권·카카오페이증권은 공개 REST 시세 API가 없어 제외(카카오 계열 시세는 `daum`).

- `--raw`/`raw=1`: 수정주가 미적용 원주가. daum/kis/kiwoom만 조회(네이버 자동 제외)
- 거래량은 소스마다 집계 기준(시간외 포함 여부 등)이 달라 약간씩 다를 수 있음. 교차검증은 시가/고가/저가/종가만 비교
- 토큰·종목코드 캐시: `~/.cache/kstock/` (`KSTOCK_CACHE`), 소스별 타임아웃 `KSTOCK_TIMEOUT`(기본 5초)
- 네이버·다음 엔드포인트는 비공식이라 예고 없이 바뀔 수 있음. 바뀌면 `--compare`로 어느 소스가 깨졌는지 바로 확인 가능

테스트: `cd stockWin && python3 -m unittest discover tests -v`
