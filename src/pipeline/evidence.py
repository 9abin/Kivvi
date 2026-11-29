"""근거: 후보 하나의 원문 인용과 치환안을 규칙으로 만든다.

  card(cand, cq, nodes, texts) -> {"target", "quote", "source_quote", "replacement"}

원칙
  · 근거 문장은 규칙이 후보 원문에서 글자 그대로 뽑는다. 원문에 없으면 싣지 않는다.
  · 치환안은 번호 이동으로 인용 번호가 밀릴 때만 규칙으로 만든다. 법적 판단 · 문안 작성은 하지 않는다.
"""

from __future__ import annotations

import re

from amendment.change_query import ChangeQuery
from search.collect import Candidate

CITE_PATHS = ("CITES_in", "CO_CITE", "CITES_internal")
TERM_PATHS = ("USES_TERM", "TERM_CORE")


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.다요함음])\s+|\n+", text or "")
    return [p.strip() for p in parts if p and p.strip()]


def _label_re(label: str) -> re.Pattern:
    """제3조를 찾되 제30조 · 제3조의2에 걸리지 않게 한다."""
    return re.compile(re.escape(label) + r"(?![0-9]|의[0-9])")


def _first(sents: list[str], pred) -> str | None:
    return next((s for s in sents if pred(s)), None)


def _verified(quote: str | None, text: str) -> str | None:
    """글자 그대로 후보 원문에 있을 때만 인정한다 (띄어쓰기 차이만 허용)."""
    if not quote:
        return None
    n = lambda s: re.sub(r"\s+", "", s)  # noqa: E731
    return quote if n(quote) in n(text) else None


def _quote(c: Candidate, cq: ChangeQuery, nodes: dict, text: str) -> tuple[str | None, str]:
    sents = _sentences(text)
    labels = [nodes[s]["label"] for s in cq.starts if s in nodes and s != c.id]   # 후보 자신은 뺀다(이동 범위 안의 조는 다른 이동 조를 인용)
    if any(p in CITE_PATHS for p in c.paths):
        q = _first(sents, lambda s: any(_label_re(lb).search(s) for lb in labels))
        if q:
            return q, "citation"
    if any(p in TERM_PATHS for p in c.paths):
        keys = [re.sub(r"\s+", "", t) for t in cq.terms + cq.term_cores]
        q = _first(sents, lambda s: any(k and k in re.sub(r"\s+", "", s) for k in keys))
        if q:
            return q, "term"
    if "PHRASE" in c.paths:
        keys = [re.sub(r"\s+", "", p) for p in cq.phrases]
        q = _first(sents, lambda s: any(k and k in re.sub(r"\s+", "", s) for k in keys))
        if q:
            return q, "phrase"
    # 그 밖의 경로: 고쳐지는 쪽의 말(제목 · 지워진 말 · 바뀌기 전 말 · 규정 이름)이 후보 원문에 나오는 문장
    q = _contains(sents, _change_keys(cq, nodes, c.id))
    if q:
        return q, "mention"
    return None, ""


def _change_keys(cq: ChangeQuery, nodes: dict, cand_id: str) -> list[str]:
    starts = [s for s in cq.starts if s in nodes and s != cand_id]
    keys = [nodes[s].get("title", "") for s in starts] + cq.old_phrases + cq.removed + cq.terms
    reg = nodes.get(cq.reg_id, {}).get("name", "")
    if reg and nodes.get(cand_id, {}).get("reg") != cq.reg_id:   # 다른 규정에서만 규정 이름이 뜻이 있다
        keys.append(reg)
    return [k for k in dict.fromkeys(re.sub(r"\s+", "", k) for k in keys) if len(k) >= 3]


def change_keys(cq: ChangeQuery, nodes: dict, cand_id: str) -> list[str]:
    """바뀌는 말(고쳐지는 조 제목 · 바뀌기 전 말 · 지워진 말 · 용어 · 다른 규정이면 규정 이름). 판단 모델 입력 자르기에도 쓴다(final_view.cand_window)."""
    return _change_keys(cq, nodes, cand_id)


def _contains(sents: list[str], keys: list[str]) -> str | None:
    return _first(sents, lambda s: any(k in re.sub(r"\s+", "", s) for k in keys)) if keys else None


def _source_quote(c: Candidate, cq: ChangeQuery, nodes: dict, texts: dict[str, str]) -> str | None:
    """고쳐지는 조 쪽에 근거가 있는 경로(고쳐지는 조가 후보를 인용 · 언급): 고쳐지는 조 원문에서 후보의 번호 · 제목이 나오는 문장."""
    nd = nodes.get(c.id, {})
    title = re.sub(r"\s+", "", nd.get("title", ""))
    label = nd.get("label", "")
    for st in cq.starts:
        text = texts.get(st, "")
        sents = _sentences(text)
        q = _first(sents, lambda s: (len(title) >= 3 and title in re.sub(r"\s+", "", s)) or (label and nd.get("reg") == cq.reg_id and _label_re(label).search(s)))
        if q:
            return _verified(q, text)
    return None


HEADING = re.compile(r"^제[0-9]+조(의[0-9]+)?\([^)]*\)\s*")


def _replacement(quote: str, cq: ChangeQuery, nodes: dict, cand_id: str) -> dict | None:
    """번호 이동에서 인용 번호가 바뀌는 경우의 치환안 (옛 번호 -> 새 번호). 한 번에 바꾼다(연쇄 치환 없음).
    같은 규정 안의 인용이거나, 다른 규정이면 문장에 고쳐지는 규정 이름이 있을 때만 낸다 (번호만으로는 어느 규정의 조인지 모른다)."""
    if cq.kind != "번호 이동" or not cq.renumber:
        return None
    reg_name = nodes.get(cq.reg_id, {}).get("name", "")
    same_reg = nodes.get(cand_id, {}).get("reg") == cq.reg_id
    if not same_reg and not (reg_name and reg_name in quote):
        return None
    mapping = {nodes[o]["label"]: n for o, n in cq.renumber.items() if o in nodes and n and nodes[o]["label"] != n}
    if not mapping:
        return None
    head = HEADING.match(quote)
    body = quote[head.end():] if head else quote
    pat = re.compile("(" + "|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)) + ")(?![0-9]|의[0-9])")
    after = pat.sub(lambda m: mapping[m.group(1)], body)
    return {"before": quote, "after": (quote[:head.end()] if head else "") + after} if after != body else None


def card(c: Candidate, cq: ChangeQuery, nodes: dict, texts: dict[str, str]) -> dict:
    nd = nodes.get(c.id, {})
    text = texts.get(c.id, "")
    quote, kind = _quote(c, cq, nodes, text)
    quote = _verified(quote, text)
    return {
        "target": f"{nd.get('label', c.id)} {nd.get('title', '')}".strip(),
        "quote": quote,
        "source_quote": _source_quote(c, cq, nodes, texts) if any(p.endswith("_out") for p in c.paths) else None,
        "replacement": _replacement(quote, cq, nodes, c.id) if quote and kind == "citation" else None,
    }
