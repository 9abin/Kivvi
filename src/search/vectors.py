"""조문 벡터 색인.

청크 = 본문 조의 항 하나(호·목 포함). 항 구분이 없는 조는 조 전체가 한 청크.
짧은 항(중앙 77자)에 맥락을 주려고 앞에 「규정명 > 제N조(제목)」을 붙인다.
부칙·별지는 넣지 않는다 (부칙은 옛 번호가 많음).

검토 화면은 DB의 pgvector를 검색한다(core.store.PgIndex). out/vector/{model}/의 파일은 평가 코드가 읽는 사본이다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # numpy·torch는 벡터 기능에서만 필요
    import numpy as np

DEFAULT_MODEL = "BAAI/bge-m3"


def build_chunks(regs: list[dict]) -> list[dict]:
    chunks = []
    for r in regs:
        for a in r["articles"]:
            if a["deleted"]:
                continue
            groups: dict[int, list[str]] = {}
            for it in a["items"]:
                groups.setdefault(it["path"][0], []).append(it["norm"])
            head = f"{r['name']} > {a['label']}" + (f"({a['title']})" if a["title"] else "")
            for hang, texts in groups.items():
                body = " ".join(t for t in texts if t)
                if not body:
                    continue
                chunks.append({
                    "id": f"{a['id']}#{hang}",
                    "text": f"{head}\n{body}",
                    "reg_id": r["reg_id"],
                    "reg_name": r["name"],
                    "hierarchy": r["hierarchy"],
                    "article_id": a["id"],
                    "label": a["label"],
                    "title": a["title"],
                    "chapter": a["chapter"],
                    "hang": hang,
                    "revised": r["revised"],
                })
        if not r["articles"] and r.get("preamble"):
            chunks += preamble_chunks(r)
    return chunks


def unit_texts(regs: dict) -> dict[str, str]:
    """검색 단위(본문 조 · 부칙의 조 · 별표 · 별지) id → 본문"""
    unit_text: dict[str, str] = {}
    for r in regs.values():
        for x in r["articles"]:
            if not x.get("deleted"):
                unit_text[x["id"]] = x["norm"]
        for ad in r.get("addenda") or []:
            for x in ad.get("articles") or []:
                unit_text[x["id"]] = x["norm"]
        for ap in r.get("appendices") or []:
            unit_text[ap["id"]] = (ap.get("title") or "") + "\n" + (ap.get("text") or "")
    return unit_text


def ext_chunks(regs: dict, nodes: dict) -> tuple[list[dict], list[str]]:
    """부칙 · 별표 · 별지 서식 청크와 임베딩 입력. 청크의 text는 키워드 검색이 보는 단위 본문."""
    from .hybrid import ext_units

    ids, texts = ext_units(regs, nodes)
    unit_text = unit_texts(regs)
    chunks = [{"id": f"{i}#ext", "reg_id": nodes[i]["reg"], "article_id": i, "hang": 0,
               "label": nodes[i].get("label", ""), "text": unit_text[i]} for i in ids]
    return chunks, texts


def preamble_chunks(r: dict) -> list[dict]:
    """조문이 없는 선언문(윤리헌장)을 청크로: 전문 1개 + 「하나, …」 항목마다 1개."""
    from parsing.normalize import normalize

    lines = [normalize(p) for p in r["preamble"] if p.strip()]
    intro = [p for p in lines if not p.startswith("하나")]
    items = [p for p in lines if p.startswith("하나")]
    parts = [("전문", intro)] + [(f"항목{n}", [p]) for n, p in enumerate(items, 1)]
    out = []
    for label, texts in parts:
        if not texts:
            continue
        aid = f"{r['reg_id']}:{label}"
        out.append({
            "id": f"{aid}#0", "text": f"{r['name']} > {label}\n" + " ".join(texts),
            "reg_id": r["reg_id"], "reg_name": r["name"], "hierarchy": r["hierarchy"],
            "article_id": aid, "label": label, "title": "", "chapter": "", "hang": 0, "revised": r["revised"],
        })
    return out


def load_model(name: str = DEFAULT_MODEL, device: str | None = None):
    import torch
    from sentence_transformers import SentenceTransformer

    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    model = SentenceTransformer(name, device=device)
    if device == "cuda":
        model.half()
    return model


def embed(model, texts: list[str], batch_size: int = 32) -> np.ndarray:
    import numpy as np

    return model.encode(texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False).astype(
        np.float32
    )


def save(out: Path, chunks: list[dict], vecs: np.ndarray, model_name: str) -> dict:
    import numpy as np

    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "embeddings.npy", vecs)
    with (out / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    meta = {"model": model_name, "count": len(chunks), "dim": int(vecs.shape[1])}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta
