"""Dense + Sparse 하이브리드 검색 (search.hybrid, impact_view.make_rag, 색인에 넣는 부칙 · 별표 청크)."""
import numpy as np

from search.hybrid import BM25, ext_units, fuse
from pipeline.impact_view import make_rag
from search.vectors import ext_chunks


def test_bm25_ranks_the_document_with_the_query_words_first():
    scores = BM25(["여비 지급 기준", "육아휴직 분할 사용", "계약 체결 절차"]).scores("육아휴직을 나누어 사용")
    assert int(np.argmax(scores)) == 1 and scores[2] == 0


def test_fuse_prefers_units_in_both_lanes_and_merges_chunks_of_one_article():
    ids = ["a", "a", "b", "c"]            # 앞 두 청크는 같은 조
    assert fuse(ids, [0, 2, 1], [2, 3], k=10) == ["b", "a", "c"]
    assert fuse(ids, [0, 2, 1], [2, 3], k=1) == ["b"]


class FakeModel:
    def encode(self, texts, normalize_embeddings=True):
        return np.array([[1.0, 0.0]])


class DenseOnlyIndex:
    """벡터 검색은 키워드가 맞는 청크를 끝내 돌려주지 않는다."""

    rows = [{"id": "1:1#0", "article_id": "1:1", "text": "여비 지급 기준"},
            {"id": "1:2#0", "article_id": "1:2", "text": "계약 체결 절차"},
            {"id": "1:별표1#ext", "article_id": "1:별표1", "text": "육아휴직 분할 사용 신청서"}]

    def chunks(self):
        return self.rows

    def search(self, qvec, reg_id, k):
        return [(0.9, self.rows[0]), (0.8, self.rows[1])]


def test_screen_search_adds_keyword_hits_to_vector_hits():
    got = make_rag(FakeModel(), DenseOnlyIndex())("육아휴직 분할", 3)
    assert set(got) == {"1:1", "1:2", "1:별표1"}   # 별표1은 BM25 순위로만 들어온다


REGS = {"1": {"reg_id": "1", "name": "가규정", "articles": [{"id": "1:1", "norm": "본문", "deleted": False}],
              "addenda": [{"articles": [{"id": "1:부칙1:1", "norm": "이 규정은 시행한다."}]}],
              "appendices": [{"id": "1:별표1", "title": "수당표", "text": "가\n\n\n나"}, {"id": "1:별표2", "title": "그래프에 없음", "text": "x"}]}}
NODES = {"1:1": {"reg": "1", "label": "제1조"}, "1:부칙1:1": {"reg": "1", "label": "부칙 제1조"}, "1:별표1": {"reg": "1", "label": "별표1"}}


def test_ext_units_cover_addenda_and_appendices_known_to_the_graph():
    ids, texts = ext_units(REGS, NODES)
    assert ids == ["1:부칙1:1", "1:별표1"]
    assert texts[1] == "가규정 > 별표1 수당표\n가\n나"


def test_ext_chunks_keep_raw_unit_text_for_keyword_search():
    chunks, texts = ext_chunks(REGS, NODES)
    assert [c["article_id"] for c in chunks] == ["1:부칙1:1", "1:별표1"]
    assert chunks[1] == {"id": "1:별표1#ext", "reg_id": "1", "article_id": "1:별표1", "hang": 0, "label": "별표1", "text": "수당표\n가\n\n\n나"}
    assert texts == ext_units(REGS, NODES)[1]
