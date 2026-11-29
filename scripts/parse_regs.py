"""규정 원문을 조문 단위 JSON으로 만든다.

  uv run python scripts/parse_regs.py
결과: out/parsed/{규정ID}.json
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from parsing.build import build_all  # noqa: E402

DATA = ROOT / "data" / "regulations"
OUT = ROOT / "out" / "parsed"


def main() -> None:
    if not any(p.is_dir() for p in DATA.iterdir()):
        sys.exit("규정 원본이 없습니다. 먼저 scripts/fetch_regs.py로 내려받으세요.")
    regs = build_all(DATA, OUT)
    rows = ["규정ID\t규정명\t위계\t개정\t조\t마지막조\t삭제조\t부칙\t별표\t별지\t번호이상	머리말불일치"]
    for r in regs:
        arts = r["articles"]
        nums = [(int(a["label"][1:].split("조")[0]), a["label"]) for a in arts]
        gaps = [f"{a[1]}→{b[1]}" for a, b in zip(nums, nums[1:]) if b[0] not in (a[0], a[0] + 1)]
        rows.append(
            "\t".join(
                map(str, [
                    r["reg_id"], r["name"], r["hierarchy"], r["revised"], len(arts),
                    arts[-1]["label"] if arts else "-", sum(a["deleted"] for a in arts), len(r["addenda"]),
                    sum(x["kind"] == "별표" for x in r["appendices"]),
                    sum(x["kind"] == "별지" for x in r["appendices"]), ",".join(gaps),
                    ",".join(r["header_mismatch"]),
                ])
            )
        )
    print("\n".join(rows))
    print(f"\n{len(regs)}건, 본문 조 {sum(len(r['articles']) for r in regs)}개 → {OUT}")


if __name__ == "__main__":
    main()
