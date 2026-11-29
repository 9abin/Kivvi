import sys
import unittest

sys.path.insert(0, "src")
sys.path.insert(0, "tests")
from parsing.build import to_records  # noqa: E402
from pipeline.impact_view import ImpactContext, run  # noqa: E402
from graph.kg import build as kg_build  # noqa: E402
from parsing.parse import parse  # noqa: E402
from test_change_query import TEXT  # noqa: E402


def make():
    reg = {"reg_id": "9", "name": "시험규정", **to_records("9", parse(TEXT.splitlines()))}
    regs = {"9": reg}
    nodes, rows = kg_build(regs, [])
    return regs, ImpactContext.from_parts(regs, nodes, rows)


class ImpactViewTest(unittest.TestCase):
    def test_unreadable_amendment_returns_error_without_candidates(self):
        regs, ctx = make()
        res = run(ctx, regs, "9", "제9조를 마음대로 고친다.", "T")
        self.assertTrue(res["error"])
        self.assertEqual(res["cands"], [])

    def test_rag_only_candidates_are_reference_tier(self):
        regs, ctx = make()
        res = run(ctx, regs, "9", '제2조제1항 중 "2회"를 "3회"로 한다.', "T", rag=lambda q, k: ["9:6", "9:2"])
        by = {c.id: c for c in res["cands"]}
        self.assertIn("9:6", by)
        self.assertNotIn("9:2", by)   # 고쳐지는 조 자신은 후보가 아니다
        self.assertEqual(by["9:6"].tier, "참고")

    def test_without_rag_only_graph_and_phrase_candidates(self):
        regs, ctx = make()
        res = run(ctx, regs, "9", '제3조제1호 중 "신원 확인 및 검증을 하는 것"을 "신원 확인 및 검증과 지속적 거래 모니터링을 하는 것"으로 한다.', "T")
        self.assertEqual(res["error"], "")
        self.assertEqual(res["cq"].kind, "정의 변경")


if __name__ == "__main__":
    unittest.main()
