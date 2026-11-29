# 실행 안내

## 필요한 것

| 항목 | 조건 |
|---|---|
| Python | 3.12 이상 |
| 패키지 관리 | [uv](https://docs.astral.sh/uv/) |
| DB | Docker (PostgreSQL 17 + pgvector) |
| 선택 | `OPENAI_API_KEY`(Luna), 판단 모델. 없으면 영향 분석 결과의 일부 단계를 건너뜀 |

## 처음 한 번 준비

```powershell
docker compose up -d --wait                      # DB. 127.0.0.1:5433
uv sync
uv run python scripts/fetch_regs.py              # 규정 원본 90건 내려받기 (알리오)
uv run python scripts/db_load.py --law           # data/law.jsonl.gz → 법령 표
uv run python scripts/parse_regs.py              # 규정 정리 → out/parsed/
uv run python scripts/extract_edges.py           # 조항 연결 추출
uv run python scripts/build_kg.py                # 지식 그래프 → out/kg/
uv run python scripts/db_load.py                 # out/ → 규정 · 그래프 표
uv run python scripts/build_vectors.py           # 의미 검색 색인
```

- 규정 원본은 저장소에 없음. `data/regulations/{규정명_고유번호}/`에 내려받음. 폴더 이름 끝 숫자는 알리오 고유번호임.
- 내려받기가 실패하면 [내려받기 목록](../data/regulations/다운로드목록.json)의 `source` 주소에서 직접 받아 `data/regulations/{folder}/{filename}`에 둠.
- `build_vectors.py`는 처음에 BGE-m3를 내려받음.
- `out/`은 DB에 넣기 전의 중간 산출물임. 다시 실행하면 새로 만들어짐.
- 다른 DB를 쓰려면 환경 변수 `KIVVI_DB_URL`을 지정함.
- 규정을 다시 적재하면 의미 검색 색인은 지워지고, 저장한 검토는 남음.

## 서버 켜기

```powershell
uv run python app/web_server.py
```

`http://127.0.0.1:8765/edit-review.html`에 접속함.

| 메뉴 | 하는 일 |
|---|---|
| 홈 | 규정 검색, 진행 안내, 최근 검토 |
| 규정 탐색 | 규정 90건 본문 읽기 |
| 영향 분석 | 1 규정 선택 → 2 조항 선택·수정안 작성 → 3 수정 전·후 비교 → 4 영향 확인·검토 |
| 검토 내역 | 저장한 검토를 다시 열어 체크·의견을 고치거나 삭제 |
| 설정, 알림, 프로필 | 아직 연결된 기능이 없음 |

- 영향 분석은 온톨로지 경로, 개정문 낱말 일치, 의미 검색(Dense + Sparse)으로 후보를 찾음. 첫 화면에 10개(확정급은 10개를 넘어도 포함)를 보이고 나머지는 「더 보기」에 둠.
- 화면은 규정 원문과 관계를 읽기만 함. 분석 초안은 `changeset` 표에, 저장한 검토는 `review` · `impact` 표에 저장함. 검토를 삭제해도 분석 초안은 남음.
- 글꼴(Pretendard)은 저장소에 없음. 받는 방법은 [글꼴 안내](../app/web/fonts/README.md)에 있고, 없으면 맑은 고딕으로 보임.

### 서버 API

| 주소 | 하는 일 |
|---|---|
| `GET /api/edit/catalog` | 규정 목록, 규정 하나의 조문 |
| `GET /api/edit/history` | 검토 목록, 검토 하나 |
| `POST /api/edit/review` | 영향 분석 |
| `POST /api/edit/save` | 검토 저장 |
| `POST /api/edit/delete` | 검토 삭제 |

## 선택 기능

꺼진 단계가 있으면 분석 결과 위에 안내 문구가 뜸.

- **Luna:** `.env` 또는 서버 환경에 `OPENAI_API_KEY`를 둠. 이때 개정 내용과 후보 조항이 외부 API로 전송됨.
- **판단 모델:** 서버를 켜기 전에 `IMPACT_DECIDE_PYTHON`(판단 모델용 Python 실행 파일)과 `IMPACT_DECIDE_MODEL`(모델 폴더)을 지정함. 꺼져 있으면 규칙 후보를 거르지 않고 모두 보여 줌.
- **의미 검색:** 색인이 없으면 이 단계를 건너뜀.

## 테스트

```powershell
uv run pytest
```

DB 테스트는 켜져 있는 DB 서버에 `kivvi_test`를 만들어 씀. 서버가 없으면 건너뜀.
