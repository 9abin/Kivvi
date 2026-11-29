import sys
import unittest

sys.path.insert(0, "src")
from search.collect import Candidate  # noqa: E402
from pipeline.final_view import cand_window, decide_inputs  # noqa: E402


def cand(cid, tier, *paths):
    c = Candidate(cid, 1.0); c.paths = list(paths); c.tier = tier
    return c


class FinalViewTest(unittest.TestCase):
    def setUp(self):
        self.cs = [cand("A:1", "확정급", "CITES_in"), cand("A:2", "확인 권장", "SAME_VALUE"), cand("A:3", "참고", "CO_MENTION", "RAG"),
                   cand("B:1", "참고", "RAG"), cand("B:2", "참고", "RAG"), cand("B:3", "참고", "RAG")]


    def test_model_inputs_skip_confirmed_rule(self):
        s = decide_inputs(self.cs, "값 변경", "개정문", "시작 조", {"A:2": "대상 조문"})
        self.assertNotIn("A:1", s)
        self.assertIn("[확인 대상 조문]\n대상 조문", s["A:2"])


class CandWindowTest(unittest.TestCase):
    """긴 조문은 앞 700자 대신 바뀌는 말 주변을 판단 모델에 넣는다."""
    def test_long_text_shows_window_around_first_key_and_keeps_head(self):
        text = "제1조(별표) 전결사항 " + "가" * 2000 + " 라. 직원의 신원 보증보험 가입 " + "나" * 500
        out = cand_window(text, ["없는말", "신원보증보험"], n=700)
        self.assertTrue(out.startswith("제1조(별표)"))
        self.assertIn("신원 보증보험 가입", out)   # 띄어쓰기가 달라도 찾는다
        self.assertLessEqual(len(out), 700)

    def test_short_text_or_no_key_is_unchanged_front(self):
        self.assertEqual(cand_window("짧은 조문", ["말"]), "짧은 조문")
        self.assertEqual(cand_window("가" * 900, ["없음"], n=700), "가" * 700)


if __name__ == "__main__":
    unittest.main()
