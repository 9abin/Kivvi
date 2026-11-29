"""out/parsed/*.json → 인용 엣지 추출·해석.

  uv run python scripts/extract_edges.py
결과: out/edges/edges_all.jsonl
"""

import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from parsing.citations import STATUS, Registry, extract_edges  # noqa: E402

PARSED = ROOT / "out" / "parsed"
OUT = ROOT / "out" / "edges"


def main() -> None:
    regs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PARSED.glob("[0-9]*.json"))]
    if len(regs) < 90:
        sys.exit("out/parsed에 90건이 필요합니다. 먼저 scripts/parse_regs.py 실행")
    registry = Registry(regs)
    edges = []
    for r in regs:
        for e in extract_edges(r, registry):
            d = e.to_dict()
            d["src_reg"] = r["reg_id"]
            d["src_name"] = r["name"]
            edges.append(d)
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "edges_all.jsonl").open("w", encoding="utf-8") as f:
        for d in edges:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    by = collections.Counter((d["src_kind"], d["target_type"], d["status"]) for d in edges)
    rows = ["출발\t대상유형\t상태\t설명\t건수"] + [
        f"{k}\t{t}\t{s}\t{STATUS.get(s, '')}\t{n}" for (k, t, s), n in sorted(by.items())
    ]
    print("\n".join(rows))
    print(f"\n엣지 {len(edges)}개 → {OUT}")


if __name__ == "__main__":
    main()
