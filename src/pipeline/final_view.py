"""판단 모델에 줄 입력을 만든다.

  states = decide_inputs(cands, kind, amendment, start_text, unit_text)   # {후보 id: 글}
  점수(0~3)는 판단 모델 환경에서 계산한다 (scripts/decide_score_pairs.py). 거르기는 impact_pipeline이 한다.
판단 모델은 걸러내기에만 쓴다. 영향 여부를 판정하지 않으며 결정은 사람이 한다.
"""

from __future__ import annotations

import re

# 판단 모델 질문
INSTR = {"값 변경": "바뀌는 값(옛 값 → 새 값)을 이 조문이 같은 사안에 대해 따로 정하거나, 인용하거나, 전제하고 있는가?",
         "정의 변경": "정의가 바뀌는 용어를 이 조문이 쓰고, 바뀌는 부분에 실제로 기대고 있는가?",
         "삭제": "삭제되는 조(항)를 이 조문이 인용하거나 그 내용에 기대고 있는가?",
         "표현 수정": "바뀌는 이름이나 말을 이 조문이 그대로 쓰고 있는가?",
         "번호 이동": "번호가 바뀌는 조를 이 조문이 번호로 인용하고 있는가?",
         "위임·법령 변경": "바뀌는 위임 · 법령 내용에 이 조문이 근거하거나 이를 인용하고 있는가?",
         "내용 변경": "바뀌는 내용에 이 조문이 기대고 있거나 같은 사안을 정하고 있는가?"}
LEVEL_Q = "이 개정이 확인 대상 조문에 얼마나 닿는가?"
# 단계마다 「직접 인용 · 사용」 기준을 적는다. 짧은 설명은 인용보다 주제 유사성에 끌린다.
LEVELS = ["전혀 닿지 않는다: 개정과 이어지는 말이나 내용이 이 조문에 없다",
          "같은 주제일 뿐이다: 업무 분야나 주제만 비슷하고, 바뀌는 조 · 말 · 사항을 이 조문이 인용하거나 쓰거나 따로 정하지 않는다",
          "닿을 가능성이 있다: 바뀌는 사항과 같은 사항을 이 조문이 따로 정하거나, 바뀌는 절차 · 직무 · 서식 · 용어를 이 조문이 전제로 쓴다",
          "확실히 닿는다: 바뀌는(삭제되는) 조 · 장 · 서식을 이 조문이 번호나 제목으로 인용하거나, 바뀌는 말을 그대로 쓴다"]


def is_rule(c) -> bool:
    """규칙 경로가 하나라도 있나 (cand_state.source_of와 같은 기준)."""
    from .cand_state import source_of
    return source_of(c.paths) == "rule"


CAND_MAX = 700


def cand_window(text: str, keys=(), n: int = CAND_MAX) -> str:
    """확인 대상 조문이 n자를 넘으면, 앞에서 자르지 않고 바뀌는 말(keys, 앞쪽이 우선)이 처음 나오는 곳 주변을 보인다.
    조 머리(앞 60자)는 남긴다. 별표처럼 긴 조문은 근거가 700자 밖에 있을 수 있다."""
    if len(text) <= n:
        return text
    for k in keys:
        m = re.search(r"\s*".join(map(re.escape, k)), text)
        if m:
            start = max(0, m.start() - n // 4)
            if start <= 60:
                return text[:n]
            return f"{text[:60]} … {text[start:start + n - 63]}"
    return text[:n]


def decide_state(kind: str, amendment: str, start_text: str, cand_text: str, keys=()) -> str:
    gq = f"{amendment}\n{start_text[:600]}"[:700]
    return f"[개정 종류] {kind}\n[개정 내용]\n{gq}\n\n[확인 대상 조문]\n{cand_window(cand_text, keys)}"


def decide_inputs(cands: list, kind: str, amendment: str, start_text: str, unit_text: dict, keys_for=None) -> dict[str, str]:
    """판단 모델이 점수를 매길 후보: 확정급이 아닌 규칙 후보 전부 + RAG만 찾은 후보 전부.
    keys_for(후보 id) -> 바뀌는 말 목록(evidence.change_keys). 주면 긴 조문은 그 말 주변을 넣는다."""
    return {c.id: decide_state(kind, amendment, start_text, unit_text.get(c.id, ""), keys_for(c.id) if keys_for else ())
            for c in cands if not (is_rule(c) and c.tier == "확정급")}
