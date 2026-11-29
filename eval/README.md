# 영향 후보 평가

개정 하나마다 「담당자가 함께 살펴봐야 하는 조」를 라벨링해 평가셋을 만들고, 파이프라인 결과를 채점하는 방법임.

**평가 자료(개정 목록, 정답, 실행 기록)는 규정 문장이 들어 있어 저장소에 없음.** 아래 순서로 직접 만듦.

## 구성

| 파일 | 내용 |
|---|---|
| [labeling/지시서.md](labeling/지시서.md) | 라벨링 지시서. B1 · B2가 따로 라벨링하고 C가 불일치를 정함 |
| [labeling/validate.py](labeling/validate.py) | 라벨 산출물 형식 검사기 |
| `resolve_ids.py` | 정답마다 시스템 단위 id를 붙임 |
| `run_eval.py`, `rag.py` | 후보 수집과 파이프라인 실행 |
| `metrics.py` | 순위 지표와 라벨 일치도 |

## 1. 라벨링

라벨러는 AI였음. **이렇게 만든 정답은 AI 초안이며, 업무 판단은 현업 검수로 확정해야 함.** 라벨러마다 아래 폴더 하나만 읽게 함.

| 준비할 것 | 내용 |
|---|---|
| `지시서.md`, `validate.py` | `labeling/`에서 복사 |
| `규정/{규정명}.txt` | 규정 전문. 조는 줄 맨 앞 `제N조(`, 별표 · 별지는 `[별표N]` 머리. 이 파일을 만드는 스크립트는 저장소에 없음 |
| `규정목록.tsv` | 규정 이름과 조 수 |
| `산출/changes.jsonl` | 가상 개정 목록. 직접 작성함 |

`changes.jsonl`은 한 줄에 개정 하나임. 아래 값은 형식을 보여 주는 예시임.

```json
{"id": "B001", "수정": {"규정": "인사규정", "조": "제30조", "항": 2, "종류": "값 변경", "개정문": "제30조제2항 중 \"2회\"를 \"3회\"로 한다."}}
```

`종류`: 값 변경, 표현 수정, 정의 변경, 삭제, 번호 이동, 위임·법령 변경, 고립 수정

B1 · B2의 산출물(`labels_B1.jsonl`, `labels_B2.jsonl`)을 C가 합쳐 `labels_final.jsonl`을 만듦. 형식과 검사 방법은 지시서에 있음.

## 2. 평가 폴더에 넣기

개발용은 `eval/dev/`, 시험용은 `eval/test/`임. 두 폴더는 git에서 제외됨.

| 파일 | 내용 |
|---|---|
| `changes.jsonl` | 라벨링에 쓴 개정 목록 |
| `labels_B1.jsonl`, `labels_B2.jsonl` | 라벨러 산출물 |
| `gold.jsonl` | 정답. `labels_final.jsonl`의 `영향`에서 확신 높음 · 중간만 남김 |

확신 낮음 라벨은 정답에 넣지 않으므로, 시스템이 그 조를 보여 주면 오답으로 셈.

## 3. 실행

[실행 안내](../docs/setup.md)의 준비를 마친 뒤 실행함. `resolve_ids.py`는 개발 · 시험 정답이 모두 있어야 함.

```powershell
uv run python scripts/build_ext_emb.py                      # 부칙 · 별표 · 별지 색인
uv run python eval/resolve_ids.py                           # 정답에 id 붙이기
uv run python eval/run_eval.py pool dev                     # 검색 후보
uv run python eval/run_eval.py pairs dev                    # 판단 모델 입력
<판단 모델용 python> scripts/decide_score_pairs.py <모델 폴더> out/eval/pairs_dev.json out/eval/decide_scores.json
uv run python eval/run_eval.py pipe dev eval/dev/pipe.jsonl # Luna 선별과 답변 (OPENAI_API_KEY 필요)
uv run python eval/metrics.py rank dev eval/dev/pipe.jsonl  # 순위 지표
uv run python eval/metrics.py kappa dev out/eval/pool_dev.json   # 라벨 일치도
```

시험 세트는 `dev`를 `test`로 바꿈. 설정은 개발 세트에서 정하고, 시험 세트는 설정을 고정한 뒤 잼.

## 채점 규칙

- 채점은 정답의 `id`(시스템 단위 id)로 함. `resolve_ids.py`가 근거문장 위치로 정함.
- 파싱한 원문에 대응이 없는 정답은 빠짐.
