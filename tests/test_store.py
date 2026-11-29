"""DB 접근 (core.store). 켜져 있는 Kivvi DB 서버에 시험용 DB(kivvi_test)를 만들어 확인한다. 서버가 없으면 건너뛴다."""
import numpy as np
import pytest

from core import store


def test_unreachable_db_says_how_to_start_it(monkeypatch):
    monkeypatch.setenv("KIVVI_DB_URL", "postgresql://kivvi:kivvi@127.0.0.1:1/kivvi")
    with pytest.raises(store.StoreError, match="docker compose up -d"):
        store.regulation_names()


def reg(reg_id, name):
    # 키 순서가 알파벳 순서와 다르다: 읽어 온 값이 파일과 같은지 본다
    return {"reg_id": reg_id, "name": name, "hierarchy": "규정", "revised": "2026-01", "source_url": "u",
            "articles": [{"id": f"{reg_id}:1", "label": "제1조", "title": "목적", "deleted": False, "text": "본문", "norm": "본문"}]}


NODES = [{"id": "9", "type": "Regulation", "name": "나"}, {"id": "9:1", "type": "Article", "reg": "9", "label": "제1조"}]
EDGES = [{"src": "9:1", "dst": "9", "type": "PART_OF", "method": "구조"}, {"src": "9:1", "dst": "8", "type": "CITES", "method": "인용", "scope": "x"}]


def test_corpus_roundtrip_keeps_content_and_order(db):
    regs = [reg("9", "나규정"), reg("8", "가규정")]
    store.replace_corpus(regs, NODES, EDGES)
    got = store.regulations()
    assert list(got) == ["8", "9"]
    assert got["9"] == regs[0] and list(got["9"]) == list(regs[0])
    assert store.regulation("8") == regs[1] and store.regulation("7") is None
    assert sorted((r["reg_id"], r["name"]) for r in store.regulation_names()) == [("8", "가규정"), ("9", "나규정")]
    nodes, edges = store.graph()
    assert list(nodes) == ["9", "9:1"] and nodes["9:1"] == {"type": "Article", "reg": "9", "label": "제1조"}
    assert edges == EDGES and [list(e) for e in edges] == [list(e) for e in EDGES]


def test_empty_database_reads_as_empty(db):
    assert store.regulations() == {} and store.graph() == ({}, []) and store.index_meta() is None
    assert store.reviews() == []


def test_law_rows_keep_order(db):
    laws = [{"id": "2", "title": "나법", "paths": ["2 둘", "1 하나"]}, {"id": "1", "title": None, "paths": []}]
    store.replace_law(laws)
    assert store.law_rows() == ({"2": "나법"}, [("2", "2 둘"), ("2", "1 하나")])
    store.replace_law(laws[:1])
    assert store.law_rows()[1] == [("2", "2 둘"), ("2", "1 하나")]


RECORD = {"id": "edit-1", "saved_at": "2026-11-30T10:00:00+09:00", "regulation": "가규정", "article": "제1조", "before": "전", "after": "후",
          "total": 2, "done": 1,
          "items": [{"id": "8:1", "regulation": "가규정", "label": "제1조", "title": "목적", "reason": "이유", "done": True, "note": "n", "badge": "b", "quote": "q", "text": "t"},
                    {"id": "9:1", "regulation": "나규정", "label": "제1조", "title": "", "reason": "", "done": False, "note": "", "badge": "", "quote": "", "text": ""}]}


def test_review_save_overwrite_list_delete(db):
    assert not store.draft_exists("edit-1")
    store.save_draft({"id": "edit-1", "reg_id": "8", "rows": []})
    assert store.draft_exists("edit-1") and store.review("edit-1") is None
    store.save_review(RECORD)
    store.save_review(RECORD)
    assert store.review("edit-1") == RECORD and list(store.review("edit-1")) == list(RECORD)
    store.save_draft({"id": "edit-2", "reg_id": "8", "rows": []})
    store.save_review(RECORD | {"id": "edit-2", "saved_at": "2026-11-30T11:00:00+09:00", "items": [], "total": 0, "done": 0})
    assert [r["id"] for r in store.reviews()] == ["edit-2", "edit-1"]
    assert store.reviews()[1] == {"id": "edit-1", "saved_at": RECORD["saved_at"], "regulation": "가규정", "article": "제1조", "total": 2, "done": 1}
    assert store.delete_review("edit-1") is True and store.delete_review("edit-1") is False
    assert store.review("edit-1") is None and store.draft_exists("edit-1")


def test_reloading_corpus_keeps_saved_reviews(db):
    store.replace_corpus([reg("8", "가규정")], NODES, EDGES)
    store.save_draft({"id": "edit-1", "reg_id": "8", "rows": []})
    store.save_review(RECORD)
    store.replace_corpus([reg("9", "나규정")], [], [])
    assert list(store.regulations()) == ["9"] and store.review("edit-1") == RECORD


def chunk(i, reg_id):
    return {"id": f"{reg_id}:{i}#0", "text": f"t{i}", "reg_id": reg_id, "article_id": f"{reg_id}:{i}", "hang": 0, "label": f"제{i}조"}


def test_pgindex_ranks_like_matrix_product(db):
    store.replace_corpus([reg("8", "가규정"), reg("9", "나규정")], [], [])
    rnd = np.random.default_rng(0)
    vecs = rnd.normal(size=(60, 16)).astype(np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    chunks = [chunk(i, "8" if i % 2 else "9") for i in range(60)]
    store.replace_chunks(chunks, vecs, {"model": "m", "dim": 16})
    assert store.index_meta() == {"model": "m", "dim": 16}
    index = store.PgIndex()
    assert index.chunks() == chunks
    for q in vecs[:5]:
        scores = vecs @ q
        want = [chunks[i] for i in np.argsort(-scores)[:10]]
        got = index.search(q, None, k=10)
        assert [c for _, c in got] == want
        assert got[0][0] == pytest.approx(float(scores.max()), abs=1e-5)
    assert {c["reg_id"] for _, c in index.search(vecs[0], "9", k=60)} == {"9"}
    store.replace_corpus([reg("8", "가규정")], [], [])   # 규정을 다시 적재하면 옛 임베딩은 지운다
    assert store.index_meta() is None and index.search(vecs[0], None, k=5) == []
