"""구축 결과를 DB에 적재한다.

  uv run python scripts/db_load.py --law    # data/law.jsonl.gz → 법령 표 (build_kg.py보다 먼저)
  uv run python scripts/db_load.py          # out/parsed, out/kg → 규정 · 지식 그래프 표
규정을 다시 적재하면 임베딩은 지워지므로 build_vectors.py를 다시 실행한다. 저장한 검토는 남는다.
"""

import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from core import store  # noqa: E402

LAW_FILE = ROOT / "data" / "law.jsonl.gz"


def _jsonl(text: str) -> list[dict]:
    return [json.loads(line) for line in text.split("\n") if line.strip()]


def read_law(path: Path = LAW_FILE) -> list[dict]:
    """법령 하나가 한 줄: {"id", "title", "paths": [조문 경로]}"""
    return _jsonl(gzip.decompress(Path(path).read_bytes()).decode("utf-8"))


def load_corpus(out: Path = ROOT / "out") -> tuple[int, int, int]:
    parsed = sorted((out / "parsed").glob("[0-9]*.json"))
    graph = [out / "kg" / "nodes.jsonl", out / "kg" / "edges.jsonl"]
    if not parsed or not all(p.is_file() for p in graph):
        sys.exit("구축 결과가 없습니다. parse_regs.py, extract_edges.py, build_kg.py를 먼저 실행하세요.")
    regs = [json.loads(p.read_text(encoding="utf-8")) for p in parsed]
    nodes, edges = (_jsonl(p.read_text(encoding="utf-8")) for p in graph)
    store.replace_corpus(regs, nodes, edges)
    return len(regs), len(nodes), len(edges)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--law", action="store_true", help="법령 표만 적재")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        store.init_schema()
        if args.law:
            laws = read_law()
            store.replace_law(laws)
            print(f"법령 {len(laws)}건, 조문 {sum(len(x['paths']) for x in laws)}개 적재")
        else:
            regs, nodes, edges = load_corpus()
            print(f"규정 {regs}건, 노드 {nodes}개, 연결 {edges}개 적재")
    except store.StoreError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
