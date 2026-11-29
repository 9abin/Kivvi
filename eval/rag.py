"""평가용 의미 검색: 파일 색인을 읽어 검토 화면과 같은 하이브리드 검색(search.hybrid)을 한다. 후보 풀(run_eval.py pool)이 쓴다.

입력: out/vector/{모델} (scripts/build_vectors.py), out/kg/ext_emb.npy · ext_ids.json (scripts/build_ext_emb.py)
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from search.hybrid import BM25, CAND, fuse  # noqa: E402

V = ROOT / "out/vector/BAAI__bge-m3"


def jl(p):
    return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]


def build_rag(ctx):
    from sentence_transformers import SentenceTransformer
    emb = np.load(V / "embeddings.npy"); emb = emb / np.linalg.norm(emb, axis=1, keepdims=True)
    chunks = jl(V / "chunks.jsonl")
    ext = np.load(ROOT / "out/kg/ext_emb.npy"); ext_ids = json.loads((ROOT / "out/kg/ext_ids.json").read_text(encoding="utf-8"))
    ids = [c["article_id"] for c in chunks] + ext_ids; E = np.vstack([emb, ext])
    bm = BM25([c["text"] for c in chunks] + [ctx.unit_text.get(k, "") for k in ext_ids])
    enc = SentenceTransformer("BAAI/bge-m3", device="cuda"); enc.max_seq_length = 512

    def rag(q, k):
        qa = enc.encode([q[:1200]], normalize_embeddings=True)[0]
        return fuse(ids, np.argsort(-(E @ qa))[:CAND], np.argsort(-bm.scores(q))[:CAND], k)
    return rag
