"""Dense + Sparse 하이브리드 검색: 벡터 순위와 글자 2-gram BM25 순위를 합친다(RRF).

검토 화면(impact_view.make_rag)과 평가(eval/rag.py)가 같은 코드를 쓴다. 부칙 · 별표 · 별지 서식도 검색 대상이다.
"""

from __future__ import annotations

import collections
import math
import re

import numpy as np

CAND = 200   # 두 순위에서 각각 합칠 청크 수
RRF_K = 60


def grams(s: str, n: int = 2) -> list[str]:
    s = re.sub(r"[^0-9A-Za-z가-힣]", "", s)
    return [s[i:i + n] for i in range(len(s) - n + 1)]


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [collections.Counter(grams(d)) for d in docs]
        self.len = np.array([sum(t.values()) for t in self.tf], dtype=float)
        self.avg = self.len.mean()
        df = collections.Counter()
        for t in self.tf:
            df.update(t.keys())
        n = len(docs)
        self.idf = {g: math.log(1 + (n - c + 0.5) / (c + 0.5)) for g, c in df.items()}
        self.inv = collections.defaultdict(list)
        for i, t in enumerate(self.tf):
            for g, f in t.items():
                self.inv[g].append((i, f))

    def scores(self, query: str) -> np.ndarray:
        out = np.zeros(len(self.tf))
        for g in set(grams(query)):
            for i, f in self.inv.get(g, ()):
                out[i] += self.idf[g] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return out


def fuse(ids: list[str], dense, sparse, k: int) -> list[str]:
    """ids[i]는 청크 i의 조 id. dense · sparse는 청크 번호의 순위. 합친 순서로 서로 다른 조 id를 k개까지."""
    rrf = collections.defaultdict(float)
    for rank in (dense, sparse):
        for r, j in enumerate(rank):
            rrf[j] += 1 / (RRF_K + r)
    out, seen = [], set()
    for j in sorted(rrf, key=lambda j: -rrf[j]):
        if ids[j] not in seen:
            seen.add(ids[j])
            out.append(ids[j])
        if len(out) >= k:
            break
    return out


def ext_units(regs: dict, nodes: dict) -> tuple[list[str], list[str]]:
    """조문 색인에 없는 단위(부칙의 조 · 별표 · 별지 서식) 중 그래프에 있는 것의 (id 목록, 임베딩 입력). 단위당 하나."""
    text = {}
    for r in regs.values():
        for ad in r.get("addenda") or []:
            for x in ad.get("articles") or []:
                text[x["id"]] = x["norm"]
        for ap in r.get("appendices") or []:
            text[ap["id"]] = (ap.get("title") or "") + "\n" + (ap.get("text") or "")
    ids = [k for k in text if k in nodes]
    texts = [f"{regs[nodes[k]['reg']]['name']} > {nodes[k].get('label', '')} {re.sub(chr(10) + '+', chr(10), text[k])}"[:1500] for k in ids]
    return ids, texts
