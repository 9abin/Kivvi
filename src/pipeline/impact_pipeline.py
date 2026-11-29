"""영향 후보 파이프라인: 수집 -> state -> 출처별 거르기 · 순위 -> 근거 -> 답변.

  out = run_pipeline(ctx, regs, reg_id, amendment, cid, rag=rag,
                     lv=lv, luna=luna_call(), writer=None)   # 기본 n_rag=50, orders=2
  out["states"]  # 후보마다 CandState (출처 · 경로 · 각 단계 결과 · 기록)
  out["rule"]    # 보이는 규칙 후보 (수집 순서 그대로)
  out["other"]   # 보이는 RAG 후보 (luna 순서)
  out["first"]   # 첫 화면: rule + other 순서로 FIRST_N개, 그 밖의 확정급은 덧붙임 (길이 가변)
  out["more"]    # 「더 보기」: 나머지 (지우지 않는다)

출처별로 할 일이 고정이다.
| 출처        | 거르기 · 순위                         | 근거                                   | 답변 (writer)                   |
| rule        | 판단 모델 점수(lv) 거르기, 순서 그대로 | 코드: 원인(경로 · 바뀐 말) + 결과(대상 조) + 원문 인용 | 원인 · 결과를 읽고 근거 문장을 쓴다 |
| rag         | luna 목록 리랭킹 (고른 것만 남김). 입력은 RAG가 찾은 후보 상위 50 | luna가 고를 때 함께 쓴 근거 (원문 대조 통과분만) | 검증된 luna 근거를 다듬어 쓴다 |

- 판단 모델은 별도 환경에서 돈다(scripts/decide_score_pairs.py). lv는 {후보 id: 점수} 또는 그 dict를 돌려주는 함수(입력 {id: 글}).
- luna · writer를 주지 않으면 그 단계는 건너뛰고 state에 「건너뜀」을 남긴다(후보를 숨기지 않는다).
- 판정하지 않는다. 결정은 사람이 한다.
"""

from __future__ import annotations

from typing import Callable

from .cand_state import CandState, build_states, by_route, found_by
from .evidence import card, change_keys
from .final_view import decide_inputs
from .luna_rerank import change_block, rank_list


def pick_for_luna(states: list[CandState], n_rag: int | None = 50) -> list[CandState]:
    """luna에 넘길 후보: RAG 후보를 수집 순서로 상위 n_rag개. 넘기지 않는 후보는 「잘림」으로 숨긴다."""
    lun = sorted(by_route(states, "luna"), key=lambda s: s.order)
    picked = lun if n_rag is None else lun[:n_rag]
    for s in lun[len(picked):]:
        s.rerank = {"by": "cut", "kept": False}
        s.log.append(f"리랭킹 전 잘림: RAG 후보 상위 {n_rag}개 밖")
    return picked


# 규칙 후보를 남기는 판단 모델 점수의 문턱
DECIDE_TH = 0.7


def _decide_bypass(s: CandState, kind: str) -> bool:
    """판단 모델을 거치지 않고 남기는 규칙 후보: 정의 변경에서 「정의가 바뀌는 용어를 씀」(USES_TERM).
    판단 모델은 이 후보가 정답이어도 낮은 점수를 준다."""
    return kind == "정의 변경" and any(p.split(":")[0] == "USES_TERM" for p in s.paths)


def apply_decide(states: list[CandState], lv: dict[str, float] | None, th: float = DECIDE_TH, kind: str = "") -> None:
    """규칙 후보: 확정급과 _decide_bypass는 항상 남기고, 나머지는 판단 모델 점수 th 이상만. 점수가 없으면 남긴다.
    남긴 후보의 순위는 수집 순서 그대로: 수집 순서에 경로의 확실성(확정급 먼저)이 이미 들어 있다."""
    rank = 0
    for s in sorted(by_route(states, "decide"), key=lambda s: s.order):
        sc = None if lv is None else lv.get(s.id)
        bypass = _decide_bypass(s, kind)
        kept = s.tier == "확정급" or bypass or sc is None or sc >= th
        s.rerank = {"by": "decide_model" if sc is not None else ("tier" if s.tier == "확정급" else "none"), "score": sc, "kept": kept}
        if bypass and sc is not None and sc < th:
            s.rerank["by"] = "bypass_uses_term"
        if kept:
            s.rerank["rank"] = rank
            rank += 1
        s.log.append(f"판단 모델: 점수 {sc if sc is None else round(sc, 2)} -> {'남김' if kept else '숨김'}")


def luna_items(states: list[CandState], nodes: dict, unit_text: dict[str, str]) -> list[dict]:
    def name(i: str) -> str:
        nd = nodes.get(i, {})
        reg = nodes.get(nd.get("reg", ""), {}).get("name", "")
        return f"{reg} {nd.get('label', i)}({nd.get('title', '')})".strip()
    return [{"id": s.id, "name": name(s.id), "found_by": found_by(s.paths), "text": unit_text.get(s.id, "")} for s in states]


# luna가 고른 후보인데 후보 조문에서 근거 구절을 확인하지 못한 경우(대조 실패 · 인용 없음) 보여 줄 문구.
# luna가 여러 후보를 한 번에 보며 쓴 이유에는 다른 후보의 내용이 섞일 수 있어,
# 화면에 사실처럼 보이지 않고 evidence.luna_reason에만 남긴다. 후보는 지우지 않는다.
UNVERIFIED_REASON = "원문에서 근거 문장을 확인하지 못했습니다. 조문을 직접 보고 관련 여부를 확인해 주세요(담당자 확인 필요)."


def apply_luna(states: list[CandState], res: dict) -> None:
    picks, order = res["picks"], {cid: k for k, cid in enumerate(res["order"])}
    for s in states:
        if s.id in order:
            p = picks[s.id]
            s.rerank = {"by": "luna", "kept": True, "rank": order[s.id], "relation": p["relation"]}
            s.evidence = {"by": "luna", "relation": p["relation"],
                          "quote": p["candidate_quote"] if p["candidate_quote_ok"] else "", "quote_verified": p["candidate_quote_ok"],
                          "source_quote": p["source_quote"] if p["source_quote_ok"] else "", "source_quote_verified": p["source_quote_ok"],
                          "reason": p["reason"] if p["candidate_quote_ok"] else UNVERIFIED_REASON,
                          "luna_reason": p["reason"], "unverified": not p["candidate_quote_ok"]}
            s.log.append(f"luna: {order[s.id] + 1}번째로 고름 ({p['relation']}), 후보 인용 {'일치' if p['candidate_quote_ok'] else '불일치(버림)'}")
        else:
            s.rerank = {"by": "luna", "kept": False}
            s.log.append("luna: 고르지 않음")


def rule_evidence(states: list[CandState], cq, nodes: dict, unit_text: dict[str, str]) -> None:
    """규칙 후보의 원인 · 결과 · 원문 인용을 코드로 만든다 (evidence.card)."""
    from search.collect import Candidate

    start = [f"{nodes.get(st, {}).get('label', st)}({nodes.get(st, {}).get('title', '')})" for st in cq.starts]
    changed = ", ".join(f"{a} -> {b}" for a, b in zip(cq.old_values, cq.new_values)) or ", ".join(cq.removed + cq.added)[:200]
    for s in states:
        if s.route != "decide" or not s.rerank.get("kept"):
            continue
        cd = card(Candidate(s.id, 0.0, list(s.paths), s.tier), cq, nodes, unit_text)
        s.evidence = {"by": "code",
                      "cause": {"kind": cq.kind, "start": start, "changed": changed, "paths": found_by(s.paths)},
                      "effect": cd["target"],
                      "quote": cd["quote"] or "", "quote_verified": bool(cd["quote"]),
                      "source_quote": cd["source_quote"] or "",
                      "target_text": "" if cd["quote"] else unit_text.get(s.id, "")[:400],   # 인용이 없으면 답변 모델이 조문 앞부분을 보고 쓴다
                      "replacement": cd["replacement"]}
        s.log.append("근거: 코드 (" + ("원문 인용 있음" if cd["quote"] else "원문 인용 없음") + ")")


def final_list(states: list[CandState]) -> dict:
    rule = sorted([s for s in states if s.route == "decide" and s.rerank.get("kept")], key=lambda s: s.rerank.get("rank", s.order))
    other = sorted([s for s in states if s.route == "luna" and s.rerank.get("kept")], key=lambda s: (s.rerank.get("rank", 10**6), s.order))
    return {"rule": rule, "other": other, "hidden": len(states) - len(rule) - len(other)}


# 첫 화면에 보일 개수. 삭제 · 번호 이동처럼 인용하는 조가 많은 개정은 후보가 많아서,
# 고정 상한으로 자르지 않고 넘는 것은 지우지 않은 채 「더 보기」로 둔다.
FIRST_N = 10


def screen(rule: list[CandState], other: list[CandState], n: int = FIRST_N) -> dict:
    """첫 화면 / 더 보기. 순서는 합친 순서(규칙 먼저) 그대로 n개, n 밖의 확정급은 첫 화면 끝에 덧붙인다."""
    ordered = rule + other
    first = ordered[:n] + [s for s in ordered[n:] if s.tier == "확정급"]
    keep = {id(s) for s in first}
    return {"first": first, "more": [s for s in ordered if id(s) not in keep]}


def decide_amendment(amendment: str, cq) -> str:
    """판단 모델에 줄 개정 내용. 「제N조를 다음과 같이 한다」(조 전체 교체, 웹 편집기)는 뒤에 조문 전체가 붙어 무엇이 바뀌었는지 안 보이므로
    바뀐 부분 요약을 앞에 둔다. 「중 A를 B로 한다」는 그대로."""
    first = amendment.strip().splitlines()[0] if amendment.strip() else ""
    if "다음과 같이 한다" not in first or not (cq.old_phrases or cq.removed or cq.added):
        return amendment
    before = ", ".join(f"「{x}」" for x in (cq.old_phrases or cq.removed)[:3])
    after = ", ".join(cq.added[:3])
    return f"{first} 바뀌는 부분: {before} → {after}\n{amendment}"


def run_pipeline(ctx, regs: dict, reg_id: str, amendment: str, cid: str, rag=None,
                 lv: dict | Callable[[dict], dict] | None = None, luna: Callable | None = None, writer: Callable | None = None,
                 n_rag: int | None = 50, orders: int = 2, seed: int = 0, rule_th: float = DECIDE_TH,
                 on_luna_error: Callable[[Exception], None] | None = None) -> dict:
    from .impact_view import run

    res = run(ctx, regs, reg_id, amendment, cid, rag=rag)
    cq = res["cq"]
    if res["error"]:
        return {"cq": cq, "states": [], "rule": [], "other": [], "first": [], "more": [], "hidden": 0, "error": res["error"], "usage": []}
    states = build_states(res["cands"])
    start = cq.starts[0] if cq.starts else None
    change_text = change_block(regs[reg_id], amendment, start)

    # 1. 규칙 후보: 판단 모델
    if callable(lv):
        rule_c = [_cand(s) for s in by_route(states, "decide")]
        lv = lv(decide_inputs(rule_c, cq.kind, decide_amendment(amendment, cq), ctx.unit_text.get(start, ""), ctx.unit_text,
                              keys_for=lambda cid: change_keys(cq, ctx.nodes, cid)))
    apply_decide(states, lv, rule_th, cq.kind)
    rule_evidence(states, cq, ctx.nodes, ctx.unit_text)

    # 2. RAG 후보: luna 목록 리랭킹 + 근거
    usage: list[dict] = []
    picked = pick_for_luna(states, n_rag)
    if luna is not None and picked:
        try:
            out = rank_list(change_text, luna_items(picked, ctx.nodes, ctx.unit_text), luna, orders=orders, seed=seed)
        except Exception as exc:
            if on_luna_error is None:
                raise
            on_luna_error(exc)
            luna = writer = None
        else:
            apply_luna(picked, out)
            usage = out["usage"]
    if luna is None:
        for s in picked:
            s.rerank = {"by": "skipped", "kept": True, "rank": s.order}
            s.log.append("luna 건너뜀: 검색 순서 그대로 보임")

    view = final_list(states)
    # 3. 답변
    if writer is not None:
        from .answer_writer import write_answers
        write_answers(view["rule"] + view["other"], amendment, change_text, ctx.nodes, writer)
    return {"cq": cq, "states": states, **view, **screen(view["rule"], view["other"]), "error": "", "usage": usage, "change_text": change_text}


def _cand(s: CandState):
    from search.collect import Candidate
    return Candidate(s.id, 0.0, list(s.paths), s.tier)

