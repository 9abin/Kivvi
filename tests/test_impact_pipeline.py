"""후보 state · 출처별 경로 · luna 목록 리랭킹 · 답변 검사. 모델 · 네트워크 없이 돈다."""
import sys
import unittest

sys.path.insert(0, "src")
from pipeline.answer_writer import write_answers  # noqa: E402
from pipeline.cand_state import build_states, source_of  # noqa: E402
from search.collect import Candidate  # noqa: E402
from pipeline.impact_pipeline import UNVERIFIED_REASON, apply_decide, apply_luna, final_list, pick_for_luna, screen  # noqa: E402
from pipeline.luna_rerank import change_block, merge, rank_list  # noqa: E402


def cand(cid, tier, *paths):
    c = Candidate(cid, 1.0); c.paths = list(paths); c.tier = tier
    return c


def reg():
    items3 = [{"id": "R:3-1", "label": "①", "text": "직원은 신청서를 제출한다.", "norm": "직원은 신청서를 제출한다."}]
    items4 = [{"id": "R:4-1", "label": "①", "text": "제3조에 따른 신청은 7일 이내 처리한다.", "norm": "제3조에 따른 신청은 7일 이내 처리한다."}]
    return {"reg_id": "R", "name": "가 지침", "articles": [
        {"id": "R:3", "label": "제3조", "title": "신청", "text": "제3조(신청) ① 직원은 신청서를 제출한다.", "norm": "제3조(신청) ① 직원은 신청서를 제출한다.", "items": items3},
        {"id": "R:4", "label": "제4조", "title": "처리", "text": "제4조(처리) ① 제3조에 따른 신청은 7일 이내 처리한다.", "norm": "제4조(처리) ① 제3조에 따른 신청은 7일 이내 처리한다.", "items": items4}]}


class StateTest(unittest.TestCase):
    def test_source_is_fixed_by_paths(self):
        self.assertEqual(source_of(["CITES_in", "RAG"]), "rule")
        self.assertEqual(source_of(["RAG"]), "rag")

    def test_route_and_cut(self):
        st = build_states([cand("A", "확정급", "CITES_in"), cand("B", "참고", "RAG"), cand("C", "참고", "RAG_NEW"), cand("E", "참고", "RAG")])
        self.assertEqual([s.route for s in st], ["decide", "luna", "luna", "luna"])
        self.assertEqual([s.id for s in pick_for_luna(st, n_rag=2)], ["B", "C"])
        self.assertEqual(st[3].rerank, {"by": "cut", "kept": False})
        self.assertIn("상위 2개 밖", st[3].log[-1])
        self.assertEqual([s.id for s in pick_for_luna(st, n_rag=None)], ["B", "C", "E"])

    def test_search_paths_have_readable_labels_on_screen(self):
        from pipeline.cand_state import found_by
        labels = found_by(["ALIAS", "CITES_DOC_NAME", "MENTIONS_ORG"])
        self.assertEqual([x for x in labels if x.startswith("경로 ")], [])

    def test_decide_keeps_confirmed_and_unscored(self):
        st = build_states([cand("A", "확정급", "CITES_in"), cand("B", "확인 권장", "USES_TERM"), cand("C", "참고", "CO_MENTION")])
        apply_decide(st, {"A": 0.0, "B": 0.1})
        self.assertEqual([s.rerank["kept"] for s in st], [True, False, True])
        # 정의 변경이면 「정의가 바뀌는 용어를 씀」은 점수가 낮아도 남긴다
        st = build_states([cand("B", "확인 권장", "USES_TERM"), cand("C", "확인 권장", "MENTIONS_TITLE")])
        apply_decide(st, {"B": 0.1, "C": 0.1}, 0.7, "정의 변경")
        self.assertEqual([s.rerank["kept"] for s in st], [True, False])
        self.assertEqual(st[0].rerank["by"], "bypass_uses_term")

    def test_first_screen_keeps_order_and_appends_confirmed_beyond_n(self):
        # 첫 화면은 합친 순서로 n개 + n 밖의 확정급, 나머지는 「더 보기」(지우지 않음)
        rule = build_states([cand("A", "확인 권장", "CO_MENTION"), cand("B", "참고", "CO_MENTION"), cand("C", "확정급", "CITES_in")])
        other = build_states([cand("D", "참고", "RAG"), cand("E", "참고", "RAG")])
        v = screen(rule, other, n=2)
        self.assertEqual([s.id for s in v["first"]], ["A", "B", "C"])
        self.assertEqual([s.id for s in v["more"]], ["D", "E"])
        self.assertEqual([s.id for s in screen(rule, other, n=10)["first"]], ["A", "B", "C", "D", "E"])


class LunaTest(unittest.TestCase):
    def items(self):
        return [{"id": "R:4", "name": "가 지침 제4조(처리)", "found_by": ["의미 검색으로 찾음"], "text": "제3조에 따른 신청은 7일 이내 처리한다."},
                {"id": "S:1", "name": "나 지침 제1조(목적)", "found_by": ["의미 검색으로 찾음"], "text": "이 지침은 목적을 정한다."}]

    def fake(self, answer_for):
        prompts = []

        def call(prompt):
            prompts.append(prompt)
            alias = {line.split("]")[0][1:]: line.split("] ")[1] for line in prompt.splitlines() if line.startswith("[C")}
            return {"selected": answer_for({v: k for k, v in alias.items()})}, {"input": 10, "output": 5}
        return call, prompts

    def test_aliases_map_back_and_quotes_are_checked(self):
        call, prompts = self.fake(lambda a: [
            {"id": a["가 지침 제4조(처리)"], "relation": "A", "source_quote": "신청서를 제출", "candidate_quote": "제3조에 따른 신청은", "reason": "신청 절차를 함께 확인할 필요가 있다."},
            {"id": "C9", "relation": "B", "source_quote": "", "candidate_quote": "", "reason": ""}])
        res = rank_list("개정문: 제3조를 삭제한다.\n개정 전 원문: 직원은 신청서를 제출한다.", self.items(), call)
        self.assertEqual(res["order"], ["R:4"])
        p = res["picks"]["R:4"]
        self.assertTrue(p["candidate_quote_ok"] and p["source_quote_ok"])
        self.assertEqual(p["relation"], "인용·준용·위임")
        self.assertIn("C1", prompts[0])
        self.assertNotIn("R:4", prompts[0])   # 원래 id는 넣지 않는다

    def test_made_up_quote_and_bad_reason_are_dropped(self):
        call, _ = self.fake(lambda a: [{"id": a["가 지침 제4조(처리)"], "relation": "C", "source_quote": "없는 구절입니다",
                                        "candidate_quote": "14일 이내 처리", "reason": "제9조 때문에 반드시 고쳐야 한다."}])
        p = rank_list("개정문: 제3조를 삭제한다.", self.items(), call)["picks"]["R:4"]
        self.assertFalse(p["candidate_quote_ok"] or p["source_quote_ok"])
        self.assertEqual(p["reason"], "")

    def test_merge_keeps_majority(self):
        mk = lambda i: {"id": i, "candidate_quote_ok": False}  # noqa: E731
        order, _ = merge([[mk("a"), mk("b")], [mk("b")], [mk("b"), mk("c")]], ["a", "b", "c"])
        self.assertEqual(order, ["b"])

    def test_apply_luna_keeps_only_verified_quotes(self):
        st = build_states([cand("R:4", "참고", "RAG"), cand("S:1", "참고", "RAG")])
        apply_luna(st, {"order": ["R:4"], "picks": {"R:4": {"relation": "인용·준용·위임", "candidate_quote": "가짜", "candidate_quote_ok": False,
                                                            "source_quote": "x", "source_quote_ok": True, "reason": "확인할 필요가 있다."}}})
        self.assertEqual(st[0].evidence["quote"], "")
        self.assertEqual(st[0].evidence["source_quote"], "x")
        self.assertFalse(st[1].rerank["kept"])
        self.assertEqual([s.id for s in final_list(st)["other"]], ["R:4"])

    def test_whole_article_deletion_is_visible(self):
        t = change_block(reg(), "제3조를 삭제한다.", "R:3")
        self.assertIn("(조 전체 삭제)", t)
        self.assertNotIn("(없음)", t)

    def test_renumber_is_not_shown_as_deletion(self):
        # 개정 후 조를 옛 번호로 찾으면 번호 이동이 「조 전체 삭제」로 보인다
        r = reg()
        r["articles"] = [a for a in r["articles"] if a["id"] == "R:3"]
        t = change_block(r, "제3조를 제4조로 한다.", "R:3")
        self.assertNotIn("조 전체 삭제", t)
        self.assertIn("번호 이동: 제3조 → 제4조", t)

    def test_insert_with_shift_shows_new_article_separately(self):
        # 신설하면서 뒤 조를 밀면, 옛 조와 새 조를 같은 조의 내용 변경으로 보이지 않는다
        t = change_block(reg(), "제4조 이하를 각각 한 조씩 뒤로 하고, 제3조의 다음에 제4조를 다음과 같이 신설한다.\n제4조(접수) 부서는 신청을 접수한다.", "R:4")
        self.assertIn("번호 이동: 제4조 → 제5조", t)
        self.assertIn("새로 들어가는 조: 가 지침 제4조(접수)", t)
        self.assertNotIn("바뀌는 부분 (개정 전)", t)


class GraphAndAnswerTest(unittest.TestCase):
    def test_writer_output_is_checked(self):
        st = build_states([cand("R:4", "참고", "RAG")])
        st[0].evidence = {"by": "luna", "relation": "인용·준용·위임", "quote": "제3조에 따른 신청은", "source_quote": "", "reason": "확인할 필요가 있다."}
        nodes = {"R": {"name": "가 지침"}, "R:4": {"reg": "R", "label": "제4조", "title": "처리"}}
        write_answers(st, "제3조를 삭제한다.", "개정문: 가 지침 제3조를 삭제한다.", nodes, lambda p: "제4조는 제3조에 따른 신청을 다루므로 확인해 볼 만하다.")
        self.assertTrue(st[0].answer["checked"])
        write_answers(st, "제3조를 삭제한다.", "개정문: 가 지침 제3조를 삭제한다.", nodes, lambda p: "제17조 때문에 반드시 고쳐야 한다.")
        self.assertFalse(st[0].answer["checked"])
        self.assertEqual(st[0].answer["text"], "")

    def test_unverified_luna_pick_says_check_needed(self):
        st = build_states([cand("R:4", "참고", "RAG"), cand("R:5", "참고", "RAG")])
        pick = lambda ok: {"relation": "같은 사항", "candidate_quote": "제3조에 따른 신청은", "candidate_quote_ok": ok,
                           "source_quote": "", "source_quote_ok": False, "reason": "콘도 이용 절차가 바뀐다."}
        apply_luna(st, {"picks": {"R:4": pick(True), "R:5": pick(False)}, "order": ["R:4", "R:5"]})
        self.assertEqual(st[0].evidence["reason"], "콘도 이용 절차가 바뀐다.")
        self.assertEqual(st[1].evidence["reason"], UNVERIFIED_REASON)
        self.assertEqual(st[1].evidence["luna_reason"], "콘도 이용 절차가 바뀐다.")
        self.assertTrue(st[1].rerank["kept"])                      # 후보는 그대로 남는다
        nodes = {"R": {"name": "가 지침"}, "R:4": {"reg": "R", "label": "제4조", "title": "처리"}, "R:5": {"reg": "R", "label": "제5조", "title": "기타"}}
        called = []
        write_answers(st, "제3조를 삭제한다.", "개정문", nodes, lambda p: called.append(p) or "제4조는 제3조에 따른 신청을 다루므로 확인해 볼 만하다.")
        self.assertEqual(len(called), 1)                           # 확인 못 한 후보는 모델을 부르지 않는다
        self.assertEqual(st[1].answer["text"], UNVERIFIED_REASON)
        self.assertNotIn("콘도", st[1].answer["text"])


def test_answer_check_blocks_invented_numbers_and_verdicts():
    from pipeline.answer_writer import valid
    src = "인사규정 제37조를 삭제한다. 취업규칙 제12조 ① 당연면직 사유는 인사규정 제37조에 따른다. 3년"
    assert valid("취업규칙 제12조가 삭제되는 인사규정 제37조를 인용하므로 사유 문구를 확인해 볼 만하다.", src)
    assert not valid("취업규칙 제45조도 함께 확인해야 한다.", src)            # 입력에 없는 조 번호
    assert not valid("이 조항은 반드시 고쳐야 한다.", src)                     # 단정
    assert not valid("보상 기간은 5년이다.", src)                              # 입력에 없는 숫자


if __name__ == "__main__":
    unittest.main()


class DecideAmendmentTest(unittest.TestCase):
    def test_rewrite_form_gets_change_summary_and_replace_form_is_unchanged(self):
        # 조 전체 교체 개정문은 판단 모델 입력(700자)에 바뀐 부분이 안 보여 요약을 앞에 둔다
        from types import SimpleNamespace
        from pipeline.impact_pipeline import decide_amendment
        cq = SimpleNamespace(old_phrases=["제36조(개인정보의 파기)"], removed=["36조"], added=["37조"])
        out = decide_amendment("제38조를 다음과 같이 한다.\n제38조(노출 방지) ...", cq)
        self.assertTrue(out.startswith("제38조를 다음과 같이 한다. 바뀌는 부분: 「제36조(개인정보의 파기)」 → 37조\n"))
        replace = '제38조제2항제4호 중 "제36조"를 "제37조"로 한다.'
        self.assertEqual(decide_amendment(replace, cq), replace)
