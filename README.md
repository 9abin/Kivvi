# 규정 개정 영향 분석 서비스, Kivvi 🥝

<img src="assets/screens/01-home.png" />

</br>

## 🖱️ 목차

| | | |
| :--- | :--- | :--- |
| [1. 프로젝트 정보](#-프로젝트-정보)</br>[2. 기획 배경](#-기획-배경)</br>[3. 서비스 화면](#-서비스-화면) | [4. 아키텍처](#-아키텍처)</br>[5. 기술 스택](#-기술-스택) | [6. 시작하기](#-시작하기)</br>[7. 팀원](#-팀원) |

</br>

## 📅 프로젝트 정보

- **프로젝트명:** 규정 개정 영향 분석 서비스, Kivvi
- **과정:** [LG CNS AI 캠퍼스](https://lgcnsaicampus.kr/), MCP 기반 Agentic AI 서비스 개발자 과정
- **교과목:** RAG 기반 지식 응답 에이전트 구현 프로젝트
- **기간:** 2026.10.01(목) ~ 2026.11.13(금)

</br>

## 💡 기획 배경

> **한 조항을 바꿀 때, 함께 확인할 규정까지**

- 규정 문서에 오류가 있으면, 정확한 사내 AI 챗봇도 틀린 정보를 제공
- 한국벤처투자 규정 점검 결과 **오류 46건** 확인, 이것이 전부는 아닐 가능성
- 규정끼리 인용 · 위임 · 같은 용어 사용 → 한 곳을 고치면 다른 곳과 불일치 발생
- 개정이 반복될수록 새 오류 누적
- 일반 RAG는 글자나 의미가 겹치지 않는 조항을 놓치고, 온톨로지만으로는 모든 경우를 미리 만들기 어려움
- **RAG + 규정 영향 온톨로지**로 영향 후보와 근거를 제시, 최종 판단은 사람이 수행

> 예) 인사규정 제30조(육아휴직) 분할 횟수를 "최대 2회"에서 "최대 3회"로 수정하면, 같은 제목의 **취업규칙 제43조(육아휴직)** 가 후보로 제시

</br>

## 📱 서비스 화면

### 💙 규정 찾기

- 홈에서 규정 이름으로 검색해 바로 시작할 수 있음
- 규정 탐색에서는 규정 90건의 본문을 읽을 수 있음(읽기 전용)

| | | |
|:---:|:---:|:---:|
| <img src="assets/screens/01-home.png" width="250px" /> | <img src="assets/screens/02-browse.png" width="250px" /> | <img src="assets/screens/03-step1.png" width="250px" /> |
| 홈 | 규정 탐색 | 1단계 · 규정 선택 |

### 💙 개정안 작성

- 바꿀 조를 고르고 수정안을 직접 씀
- 수정 전·후를 나란히 놓고 바뀐 부분을 확인함

| | | |
|:---:|:---:|:---:|
| <img src="assets/screens/04-step2-pick.png" width="250px" /> | <img src="assets/screens/05-step2-edit.png" width="250px" /> | <img src="assets/screens/06-step3-compare.png" width="250px" /> |
| 2단계 · 조 선택 | 2단계 · 수정안 작성 | 3단계 · 수정 전후 비교 |

### 💙 영향 검토

- 영향 후보를 근거 문장, 확인할 점, 원문과 함께 보여 줌
- 후보마다 검토 완료를 표시하고 검토 의견을 남김(최대 500자)

| | | |
|:---:|:---:|:---:|
| <img src="assets/screens/07-step4-loading.png" width="250px" /> | <img src="assets/screens/08-step4-result.png" width="250px" /> | <img src="assets/screens/09-step4-review.png" width="250px" /> |
| 4단계 · 분석 중 | 4단계 · 영향 후보 | 4단계 · 검토 의견 |

### 💙 검토 내역

- 저장한 검토를 다시 열어 체크와 의견을 고치거나 지울 수 있음

| |
|:---:|
| <img src="assets/screens/10-history.png" width="250px" /> |
| 검토 내역 |

</br>

## 🧩 아키텍처

### 시스템 구성

<img src="assets/architecture.svg" />

### 영향 분석 파이프라인

<img src="assets/pipeline.svg" />

**① 변경 분석**

- 개정문에서 수정 종류와 시작 조 결정

**② 후보 수집**

| 유형 | 검색기 | 후보 성격 |
| --- | --- | --- |
| 규칙 기반 검색 | 규정 영향 온톨로지(그래프 탐색), 개정문 낱말 일치(바뀌기 전 말 등을 원문에서 그대로 찾음) | 찾은 이유를 코드로 설명할 수 있음 |
| RAG | Dense(임베딩) + Sparse(키워드) 하이브리드 검색 | 유사해서 가져옴 |

**③ 필터링 (후보 유형별)**

| 후보 | 필터링 | 방법 |
| --- | --- | --- |
| 규칙 후보 | 판단 모델 | 점수를 매겨 문턱 0.7 미만을 거름. 확정급과 정의가 바뀌는 용어를 쓰는 조는 항상 남김 |
| RAG 후보 | LLM (gpt-5.6-luna) | 상위 50개를 한 번에 보고 선별, 순서, 근거를 함께 냄 |

원문과 일치하는 인용만 쓰고, 일치하는 인용이 없으면 "원문에서 근거를 확인하지 못함, 담당자 확인 필요"로 표시함.

**④ 근거 작성 · 사람 검토**

- 남은 후보마다 찾은 경로와 원문 인용으로 이유 작성
- 충돌은 확정하지 않고, 담당자가 후보마다 검토 완료와 의견을 남겨 최종 판단

**후보로 보는 영향 6가지**

주제만 비슷한 조는 제외하고, 아래 유형 중 하나에 해당할 가능성이 있는 조만 후보로 보여 줌.

| 유형 | 내용 |
| --- | --- |
| 인용 | 고치는 조를 번호나 제목으로 가리킴 |
| 준용 · 위임 | 고치는 조를 준용하거나, 사항을 맡기거나 맡음 |
| 같은 사항 | 같은 사항(값 · 기간 · 대상 · 주체 · 절차)을 따로 정해, 고친 뒤 서로 어긋날 수 있음 |
| 정의 용어 | 정의가 바뀌는 용어를 씀 |
| 전제 | 삭제 · 변경되는 절차 · 직무 · 서식을 전제로 씀 |
| 2단계 | 영향받는 조를 다시 인용해서 수정 내용이 이어짐 |

### 사용 모델

- 임베딩: BGE-m3
- 판단 모델(규칙 후보 필터링): Kanana-2-v-decide-3b
- LLM(RAG 후보 필터링 · 근거 작성): gpt-5.6-luna (OpenAI API)

### 데이터 구조 (ERD)

PostgreSQL 한 곳에 저장함. 실선은 외래 키, 점선은 ID로만 이어지는 관계임. 표 정의는 [sql/schema.sql](sql/schema.sql)에 있음.

```mermaid
erDiagram
    documents ||--o{ chunks : "조·항 청크"
    documents ||..o{ kg_node : "소속"
    kg_node ||..o{ kg_edge : "시작"
    kg_node ||..o{ kg_edge : "도착"
    documents ||..o{ changeset : "수정 대상"
    changeset ||--o| review : "저장한 검토"
    review ||--o{ impact : "영향 후보"
    law_documents ||--o{ law_chunks : "조문"

    documents {
        text reg_id PK "고유번호"
        text name "규정명"
        text hierarchy "위계"
        text revised "개정일"
        json record "조·항·부칙·별표"
    }
    chunks {
        text id UK "청크 ID"
        text reg_id FK "규정"
        text article_id "조"
        int hang "항"
        text text "본문"
        vector embedding "임베딩"
    }
    kg_node {
        text id UK "노드 ID"
        text type "노드 종류"
        json data "이름·조 번호 등"
    }
    kg_edge {
        text src "시작 노드"
        text dst "도착 노드"
        text type "관계 종류"
        json data "만든 규칙·근거 문구"
    }
    changeset {
        text id PK "개정안 ID"
        text reg_id "수정한 규정"
        json draft "개정문·대비표"
        timestamptz created_at "작성 시각"
    }
    review {
        text changeset_id PK "개정안"
        text saved_at "저장 시각"
        text before_text "수정 전"
        text after_text "수정 후"
        int total "후보 수"
        int done "검토 완료 수"
    }
    impact {
        text changeset_id FK "개정안"
        int position "순서"
        text candidate_id "영향받는 조"
        text reason "근거 문장"
        boolean done "검토 완료"
        text note "검토 의견"
    }
    law_documents {
        text id UK "법령 ID"
        text title "법령명"
    }
    law_chunks {
        text document_id FK "법령"
        text path "조문 경로"
    }
```

</br>

## 🔎 기술 스택

### AI / Model

<div>
  <img src="https://img.shields.io/badge/PyTorch-EE4C2C?style=flat&logo=pytorch&logoColor=white"/>
  <img src="https://img.shields.io/badge/Hugging Face-FFD21E?style=flat&logo=huggingface&logoColor=black"/>
  <img src="https://img.shields.io/badge/OpenAI API-412991?style=flat&logo=openai&logoColor=white"/>
</div>

### Backend / Data

<div>
  <img src="https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white"/>
  <img src="https://img.shields.io/badge/uv-DE5FE9?style=flat&logo=uv&logoColor=white"/>
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat&logo=postgresql&logoColor=white"/>
  <img src="https://img.shields.io/badge/pgvector-336791?style=flat&logo=postgresql&logoColor=white"/>
  <img src="https://img.shields.io/badge/Docker-2496ED?style=flat&logo=docker&logoColor=white"/>
</div>

### Frontend

<div>
  <img src="https://img.shields.io/badge/HTML5-E34F26?style=flat&logo=html5&logoColor=white"/>
  <img src="https://img.shields.io/badge/CSS3-1572B6?style=flat&logo=css3&logoColor=white"/>
  <img src="https://img.shields.io/badge/JavaScript-F7DF1E?style=flat&logo=javascript&logoColor=black"/>
</div>

### Collaboration Tool

<div>
  <img src="https://img.shields.io/badge/GitHub-181717?style=flat&logo=github&logoColor=white"/>
  <img src="https://img.shields.io/badge/Notion-000000?style=flat&logo=notion&logoColor=white"/>
  <img src="https://img.shields.io/badge/Figma-F24E1E?style=flat&logo=figma&logoColor=white"/>
</div>

</br>

## 🚀 시작하기

- 필요: Python 3.12 이상, [uv](https://docs.astral.sh/uv/), Docker
- 규정 원본: 저장소에 넣지 않음. 아래 `fetch_regs.py`가 [알리오](https://alio.go.kr)에서 `data/regulations/`로 내려받음 ([내려받기 목록](data/regulations/다운로드목록.json))

```powershell
docker compose up -d --wait                      # DB (PostgreSQL + pgvector)
uv sync
uv run python scripts/fetch_regs.py              # 규정 원본 90건 내려받기 (알리오)
uv run python scripts/db_load.py --law           # 법령 제목 · 조문 경로 적재
uv run python scripts/parse_regs.py              # 규정 90건 정리
uv run python scripts/extract_edges.py           # 조항 연결 추출
uv run python scripts/build_kg.py                # 지식 그래프
uv run python scripts/db_load.py                 # 규정 · 그래프 적재
uv run python scripts/build_vectors.py           # 의미 검색 색인 (BGE-m3)
uv run python app/web_server.py
```

- 접속: http://127.0.0.1:8765/edit-review.html
- 전체 결과에는 `OPENAI_API_KEY`, 판단 모델이 추가로 필요 → [실행 안내](docs/setup.md)

### 폴더 구조

```
Kivvi/
│
├── 📂 app/                       # 웹 서버와 화면
│   └── web/                      # Kivvi 화면 (edit-review.html · css · js)
│
├── 📂 src/                       # 핵심 코드
│   ├── parsing/                  # 원문 읽기 · 구조화
│   ├── amendment/                # 개정문 해석 · 적용
│   ├── graph/                    # 규정 관계 지식 그래프
│   ├── search/                   # 영향 후보 찾기
│   ├── pipeline/                 # 후보 거르기 · 근거 · 답변
│   └── core/                     # DB 접근 · 모델 호출
│
├── 📂 scripts/                   # 구축 · 적재 스크립트
├── 📂 sql/                       # DB 표 정의
├── 📂 data/                      # 법령 제목 · 조문 경로, 규정 원본(내려받음)
├── 📂 eval/                      # 평가 방법 (라벨링 지시서 · 채점 코드)
├── 📂 tests/                     # 테스트
│
├── 📂 docs/                      # 문서
│
├── 📂 assets/                    # README 그림 (화면 캡처 · 구조도)
│
├── docker-compose.yml            # DB (PostgreSQL + pgvector)
└── pyproject.toml                # 의존성 (uv)
```

설명 문서: [실행 안내](docs/setup.md) · [데이터, 온톨로지, 평가](docs/ontology-and-evaluation.md) · [평가 폴더 안내](eval/README.md)

</br>

## 🥝 팀원

| Name | Roles | GitHub |
| :-- | :-- | :-- |
| 김가빈 | Frontend, Backend, Design | [@9abin](https://github.com/9abin) |
| 박형건 | 팀장, Frontend, Backend | [@Broogun](https://github.com/Broogun) |
| 이민형 | Frontend, Design | [@minhyeongi-lab](https://github.com/minhyeongi-lab) |
| 한석희 | Frontend, Backend | [@han14308](https://github.com/han14308) |
