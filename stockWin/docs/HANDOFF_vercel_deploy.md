# stockWin Vercel 배포 요청서 (Claude in Chrome용)

> **상태: 배포 완료 (2026-12-12)** → https://stockwin-flame.vercel.app/
> 4번 검증표 전 항목 통과 (Vercel 서울 리전 `icn1`, 소스 응답 11~42ms, 페이지 전체 응답 0.3~0.6초).
> 배포 중 수정: `api/index.py`에 `class handler(Handler)` 직접 정의(Vercel 함수 인식), 장중 자동 갱신 기본값 꺼짐.

> 이 문서를 Claude in Chrome에 그대로 붙여 넣고 "이 문서대로 진행해 줘"라고 요청하세요.
> 모든 답변과 보고는 **한국어**로 해 주세요.

## 1. 배경

- 저장소: https://github.com/jeradior/hainsoft (공개 저장소)
- 브랜치: `claude/peaceful-turing-7lju72` (이 저장소의 기본 브랜치이며 유일한 브랜치)
- 프로젝트 폴더: `stockWin/`
- 목적: KOSPI/KOSDAQ 종목의 날짜별 시가·고가·저가·종가·거래량을 웹에서 조회. **장중에는 조회 시점의 실시간 시세**를 보여 줘야 함
- 왜 Vercel인가: 네이버·다음 시세 API는 브라우저 직접 호출(CORS)을 막고 있어 GitHub Pages 같은 정적 호스팅으로는 실시간 조회가 불가능함. 서버 측 함수가 필요해서 Vercel(무료 Hobby 플랜)을 선택함

## 2. 이미 완료된 것 (코드는 모두 GitHub에 푸시됨)

| 파일 | 역할 |
|---|---|
| `stockWin/tools/kstock.py` | 조회 엔진. 네이버·다음·네이버차트(+키가 있으면 한투·키움)에 동시 요청 후 가장 빠른 응답 사용 |
| `stockWin/web/server.py` | HTTP 핸들러 + API (`/api/ohlc`, `/api/compare`, `/api/search`, `/api/health`) |
| `stockWin/web/static/index.html` | 한글 웹 화면 (캔들차트, 시세표, CSV, 교차검증, 다크모드, 장중 배지와 30초 자동 갱신) |
| `stockWin/api/index.py` | Vercel Python 함수 진입점 (`server.Handler` 재사용) |
| `stockWin/vercel.json` | 서울 리전(`icn1`), `/api/*` → 함수, `/` → 웹 화면 |
| `stockWin/.vercelignore` | 테스트·문서 등 배포 제외 |

- 클라우드 환경에서 실제 시세로 검증 완료: 네이버·다음·네이버차트 3개 소스의 시가·고가·저가·종가가 일치함
- 단위 테스트 15개 통과
- **아직 안 된 것: Vercel 실제 배포** ← 이번 요청

## 3. 요청 작업: Vercel 배포

사용자는 크롬에서 Vercel과 GitHub에 로그인된 상태입니다.

1. **플랜 확인**: 계정이 **Hobby(무료, 기간 제한 없음)**인지 확인. Pro 체험(Trial)으로 시작돼 있으면 Settings → Billing에서 Hobby로 전환하거나, 사용자에게 먼저 알리고 지시를 받을 것. **결제 정보는 입력하지 말 것**
2. https://vercel.com/new 에서 `jeradior/hainsoft` 저장소 **Import**
   - 목록에 없으면 "Adjust GitHub App Permissions"로 해당 저장소 접근 허용 (사용자 확인 후)
3. 설정 화면에서:
   - **Project Name**: `hainsoft` 또는 `stockwin` (사용 가능한 이름)
   - **Framework Preset**: `Other`
   - **Root Directory**: `stockWin` ← **반드시 지정**
   - Build/Output 설정, 환경변수: 건드리지 않음
4. **Deploy** 클릭 후 완료까지 대기
5. 배포 주소(예: `https://hainsoft-xxxx.vercel.app`) 확인

## 4. 배포 후 검증 (브라우저에서 직접 열어 확인)

| 확인 항목 | 주소 | 기대 결과 |
|---|---|---|
| 상태 | `/api/health` | `{"ok": true, "sources": ["naver", "daum", "naverx"]}` |
| 시세 | `/api/ohlc?stock=005930&days=5` | 삼성전자 5거래일 시세 JSON, `"name": "삼성전자"` |
| 종목명 | `/api/ohlc?stock=삼성전자&date=2026-12-10` | 2026-12-10 종가 186,700 |
| 휴장일 | `/api/ohlc?stock=247540&date=2026-12-06` | `note`에 "직전 거래일 2026-12-04" |
| 교차검증 | `/api/compare?stock=035720&days=5` | `"mismatches": []` |
| 화면 | `/` | stockWin 화면이 뜨고, `삼성전자` 조회 시 차트와 시세표 표시 |

## 5. 문제가 생기면

- 빌드/함수 오류: Vercel 대시보드 → Deployments → 해당 배포 → **Logs / Functions** 탭의 오류 메시지를 그대로 보고
- `/api/*`가 404: Root Directory가 `stockWin`인지 다시 확인
- `/api/ohlc`가 502 "모든 소스 실패": Vercel 서버에서 네이버·다음 접속이 막힌 경우일 수 있음. 응답의 `error` 문구 전체를 보고
- `/`가 404: `vercel.json`의 rewrites 적용 여부 확인 후 보고
- 같은 동작이 2~3번 실패하면 더 시도하지 말고 상황을 정리해서 사용자에게 보고

## 6. 보고 형식 (한국어)

1. 배포 주소
2. 4번 검증표의 항목별 결과 (성공/실패와 실제 응답 요약)
3. 발생한 오류와 조치 내용
4. ~~남은 결정 사항: 장중 30초 자동 갱신 기능 유지 여부~~ → 유지하되 기본값 꺼짐으로 결정

## 참고

- 배포 이후에는 GitHub 브랜치에 푸시할 때마다 Vercel이 자동으로 재배포함
- 한국투자증권·키움 API 키는 아직 사용하지 않음. 나중에 쓸 경우 Vercel 프로젝트 Settings → Environment Variables에 `KIS_APP_KEY`, `KIS_APP_SECRET`, `KIWOOM_APP_KEY`, `KIWOOM_SECRET_KEY`를 등록 (채팅에 키 값을 적지 말 것)
- 미래에셋·카카오페이증권은 공개 시세 API가 없어 제외 (카카오 계열 시세는 다음 소스가 담당)
