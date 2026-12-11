# hainsoft

## 에이전트

### 1. `kr-stock-price`: KOSPI/KOSDAQ 종목 일별 시세 조회
`.claude/agents/kr-stock-price.md` / 엔진 `tools/kstock.py`

여러 소스에 **동시에** 요청하고 가장 먼저 유효한 응답을 쓴다(race). 한 소스가 막히거나 느려도 다른 소스가 응답한다.

| 소스 | 엔드포인트 | 인증 | 비고 |
|---|---|---|---|
| `naver` | api.finance.naver.com/siseJson.naver | 없음 | 기간 지정, 기본 1순위 |
| `daum` | finance.daum.net/api/charts | 없음(Referer) | 카카오 운영, 수정/원주가 선택 |
| `naverx` | fchart.stock.naver.com/sise.nhn | 없음 | 개수 기반 백업 |
| `kis` | 한국투자증권 Open API `FHKST03010100` | `KIS_APP_KEY`, `KIS_APP_SECRET` | 100건 단위 자동 분할, 토큰 캐시 |
| `kiwoom` | 키움 REST API `ka10081` | `KIWOOM_APP_KEY`, `KIWOOM_SECRET_KEY` | 토큰 캐시 |

미래에셋증권과 카카오페이증권은 공개 REST 시세 API가 없어 제외했다(카카오 계열 시세는 `daum`이 담당).

```bash
python3 tools/kstock.py 삼성전자 --date 2026-12-10
python3 tools/kstock.py 005930 --days 20 --format json
python3 tools/kstock.py 247540 --from 2026-12-01 --to 2026-12-10 --compare
```

- `--compare`: 모든 소스를 끝까지 받아 날짜·항목별 불일치를 출력(데이터 검증용)
- `--raw`: 수정주가 미적용 원주가. 이 경우 daum/kis/kiwoom만 조회(네이버 자동 제외)
- 거래량은 소스마다 집계 기준(시간외 포함 여부 등)이 달라 약간씩 다를 수 있음. `--compare`는 시가/고가/저가/종가만 비교
- 토큰·종목코드 캐시: `~/.cache/kstock/` (`KSTOCK_CACHE`로 변경), 타임아웃 `KSTOCK_TIMEOUT`(기본 5초)

테스트: `python3 -m unittest discover tests -v`
