"""조문 벡터 색인을 만든다 (90건 전체).

  uv run python scripts/build_vectors.py
결과: DB의 chunks 표(pgvector) — 본문 조 청크와 부칙 · 별표 · 별지 서식. 평가용 사본(본문 조만)은 out/vector/BAAI__bge-m3/
먼저 db_load.py로 규정을 적재한다. 검토 화면은 마지막으로 만든 색인 하나를 쓴다.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from core import store  # noqa: E402
from search.vectors import DEFAULT_MODEL, build_chunks, embed, ext_chunks, load_model, save  # noqa: E402


OUT = ROOT / "out" / "vector" / DEFAULT_MODEL.replace("/", "__")


def main() -> None:
    regs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "out" / "parsed").glob("[0-9]*.json"))]
    chunks = build_chunks(regs)
    try:
        nodes = store.graph()[0]
        if not nodes:
            sys.exit("DB에 규정과 그래프가 없습니다. 먼저 scripts/db_load.py를 실행하세요.")
    except store.StoreError as e:
        sys.exit(str(e))
    t = time.time()
    model = load_model()
    vecs = embed(model, [c["text"] for c in chunks])
    extra_chunks, extra_texts = ext_chunks({r["reg_id"]: r for r in regs}, nodes)
    model.max_seq_length = 512   # 부칙 · 별표는 길어서 앞 512 토큰만 (평가 색인과 같다)
    extra_vecs = embed(model, extra_texts, batch_size=16)
    meta = save(OUT, chunks, vecs, DEFAULT_MODEL)
    store.replace_chunks(chunks + extra_chunks, np.vstack([vecs, extra_vecs]), meta)
    print(f"{len(regs)}건, 청크 {len(chunks)}개 + 부칙 · 별표 {len(extra_chunks)}개, 차원 {vecs.shape[1]}, {time.time() - t:.0f}초 → {OUT}")


if __name__ == "__main__":
    main()
