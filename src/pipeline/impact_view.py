"""검토 화면용 영향 후보: 개정문 -> 변경 분석 -> 후보 수집.

  ctx = load_context(root, regs)                 # out/kg가 없으면 None
  res = run(ctx, regs, reg_id, amendment, cid, rag=None)
  res["cq"], res["cands"], res["error"]

화면이 부르는 얇은 층이다. 후보를 확정하거나 충돌을 판정하지 않는다. 결정은 사람이 한다.
의미 검색(rag)은 선택: 없으면 그래프 · 문구 후보만 나온다. 의미 검색은 Dense + Sparse 하이브리드이고 부칙 · 별표 · 서식도 찾는다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from amendment.amend import AmendError, apply, parse_amendment
from amendment.change_query import _art_text, analyze
from search.collect import collect
from search.hybrid import BM25, CAND, fuse
from search.vectors import unit_texts
from graph.kg import KG


@dataclass
class ImpactContext:
    nodes: dict
    kg: KG
    unit_text: dict[str, str]
    ntext: dict[str, str]

    @classmethod
    def from_parts(cls, regs: dict, nodes: dict, edge_rows: list[dict]) -> "ImpactContext":
        unit_text = unit_texts(regs)
        ntext = {k: re.sub(r"\s+", "", v) for k, v in unit_text.items()}
        return cls(nodes, KG(nodes, edge_rows), unit_text, ntext)

    def find(self, term: str) -> list[str]:
        t = re.sub(r"\s+", "", term)
        return [k for k, v in self.ntext.items() if t in v]


def _jl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def load_context(root: Path, regs: dict) -> ImpactContext | None:
    nodes_p, edges_p = root / "out" / "kg" / "nodes.jsonl", root / "out" / "kg" / "edges.jsonl"
    if not (nodes_p.exists() and edges_p.exists()):
        return None
    nodes = {r["id"]: {k: v for k, v in r.items() if k != "id"} for r in _jl(nodes_p)}
    return ImpactContext.from_parts(regs, nodes, _jl(edges_p))


def make_rag(model, index) -> Callable[[str, int], list[str]]:
    """Dense(벡터) + Sparse(BM25) 하이브리드 의미 검색. 조 단위로 중복을 없앤다.

    index: chunks() → 색인한 청크 전부, search(qvec, None, k) → [(점수, 청크)] (core.store.PgIndex)
    """
    chunks = index.chunks()
    row = {c["id"]: i for i, c in enumerate(chunks)}
    ids = [c["article_id"] for c in chunks]
    bm25 = BM25([c["text"] for c in chunks])

    def rag(q: str, k: int) -> list[str]:
        qvec = model.encode([q[:1200]], normalize_embeddings=True)[0]
        dense = [row[c["id"]] for _, c in index.search(qvec, None, k=CAND)]
        return fuse(ids, dense, np.argsort(-bm25.scores(q))[:CAND], k)
    return rag


def _clause_query(old_a, texts: dict, amendment: str) -> str:
    """개정문의 따옴표 안 옛 문구가 들어 있는 항(없으면 조 원문)에 개정문을 이어 붙인 글."""
    q = re.findall(r'"([^"]+)"', amendment)
    old = re.sub(r"\s+", "", q[0]) if q else ""
    base = texts["old"]
    if old and old_a:
        hit = [it["text"] for it in (old_a.get("items") or []) if old in re.sub(r"\s+", "", it.get("text", ""))]
        if hit:
            base = min(hit, key=len)
    return f"{base} {amendment}"[:1500]


def _fuse_clause(all_cands: list, rag_fn, old_a, texts: dict, amendment: str, k: int = 50) -> list:
    """기존 후보 순서와 항 질의 의미 검색 순위를 순위 합치기(RRF)로 섞는다. 새로 들어오는 후보의 경로 이름은 기존 의미 검색과 같은 RAG."""
    from search.collect import Candidate, _tier
    lane = rag_fn(_clause_query(old_a, texts, amendment), k)
    by_id = {c.id: c for c in all_cands}
    sc = {c.id: 1 / (60 + r) for r, c in enumerate(all_cands)}
    for r, a in enumerate(lane):
        sc[a] = sc.get(a, 0.0) + 1 / (60 + r)
        if a not in by_id:
            c = Candidate(a, 0.2 - 0.001 * r)
            c.paths.append("RAG")
            c.tier = _tier(c.paths)
            by_id[a] = c
    return [by_id[a] for a in sorted(sc, key=lambda a: -sc[a])]


def run(ctx: ImpactContext, regs: dict, reg_id: str, amendment: str, cid: str, rag: Callable[[str, int], list[str]] | None = None,
        rag_k: int = 30) -> dict:
    cq = analyze(regs[reg_id], amendment, cid)
    if cq.kind == "분석 실패":
        return {"cq": cq, "cands": [], "error": cq.error or "개정문을 읽지 못함"}
    start = cq.starts[0] if cq.starts else None
    old_a = next((x for x in regs[reg_id]["articles"] if x["id"] == start), None)
    try:
        new_reg = apply(regs[reg_id], parse_amendment(amendment))[0]
    except AmendError:   # 별지 서식 · 별표를 고치는 개정문은 조 단위 적용기가 못 읽는다: 대상 본문은 서식 본문을 쓴다
        new_reg = regs[reg_id]
    new_a = next((x for x in new_reg["articles"] if old_a and x["label"] == old_a["label"]), old_a)
    appx = "" if old_a else ctx.unit_text.get(start, "")[:600]
    texts = {"title": (old_a or {}).get("title") or "", "old": _art_text(old_a)[:600] if old_a else appx, "new": _art_text(new_a)[:600] if new_a else appx, "amend": amendment}
    exclude = set() if cq.kind == "번호 이동" else set(cq.starts)

    def rag_fn(q: str, k: int) -> list[str]:
        return [a for a in (rag(q, k + len(exclude)) if rag else []) if a not in exclude][:k]

    cands = collect(ctx.kg, cq, ctx.find, rag_fn, texts, rag_k=rag_k)
    if rag:   # 개정된 항으로 의미 검색을 한 번 더 해서 순위를 합친다
        cands = _fuse_clause(cands, rag_fn, old_a, texts, amendment)
    return {"cq": cq, "cands": cands, "error": ""}
