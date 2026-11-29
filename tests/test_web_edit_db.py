"""검토 화면 API(app/web_edit.py)가 DB를 읽고 쓰는지. 파일(out/)은 쓰지 않는다."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import web_edit  # noqa: E402
from core import store  # noqa: E402
from parsing.build import to_records  # noqa: E402
from parsing.parse import parse  # noqa: E402

CID = "edit-" + "0" * 32
LINES = ["가규정", "제1조(목적) 이 규정은 본문을 정한다."]
REG = {"reg_id": "8", "name": "가규정", "hierarchy": "규정", **to_records("8", parse(LINES))}


def test_catalog_reads_db(db):
    assert web_edit.catalog() == {"regulations": []}
    store.replace_corpus([REG, REG | {"reg_id": "9", "name": "가가규정", "articles": []}], [], [])
    assert web_edit.catalog() == {"regulations": [{"id": "9", "name": "가가규정"}, {"id": "8", "name": "가규정"}]}
    assert web_edit.catalog("8")["articles"][0]["id"] == "8:1"
    with pytest.raises(web_edit.AmendError, match="찾지 못했습니다"):
        web_edit.catalog("7")


def test_save_needs_draft_then_history_and_delete(db):
    body = {"id": CID, "regulation": "가규정", "article": "제1조", "before": "전", "after": "후", "items": [{"id": "8:1", "done": True, "note": "의견"}]}
    assert "분석 결과를 찾지 못했습니다" in web_edit.save_review(body)["error"]
    assert "저장된 검토가 없습니다" in web_edit.delete_review({"id": CID})["error"]
    store.save_draft({"id": CID, "reg_id": "8"})
    assert web_edit.save_review(body)["ok"] and web_edit.save_review(body)["total"] == 1
    assert [r["id"] for r in web_edit.history()["items"]] == [CID]
    assert web_edit.history(CID)["items"][0]["note"] == "의견"
    assert web_edit.delete_review({"id": CID}) == {"ok": True}
    assert web_edit.history() == {"items": []} and "저장된 검토가 없습니다" in web_edit.history(CID)["error"]


def test_analysis_before_loading_says_what_to_run(db):
    store.replace_corpus([REG], [], [])
    article = web_edit.catalog("8")["articles"][0]
    out = web_edit.submit({"reg_id": "8", "article_id": "8:1", "version": article["version"], "edited": article["text"].replace("본문", "바뀐 본문")})
    assert "db_load.py" in out["error"]


def test_missing_vector_index_is_reported_as_before(db):
    web_edit.rag_backend.cache_clear()
    with pytest.raises(FileNotFoundError):
        web_edit.rag_backend()
