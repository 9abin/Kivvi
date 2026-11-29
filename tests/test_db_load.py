"""적재 (scripts/db_load.py)와 DB의 법령을 읽는 지식 그래프 구축."""
import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_kg  # noqa: E402
import db_load  # noqa: E402
from core import store  # noqa: E402

LAWS = [{"id": "1", "title": "가법", "paths": ["2의3 육아휴직", "부칙", "1 목적"]}, {"id": "2", "title": None, "paths": ["1 목적"]}]


def test_law_file_loads_and_feeds_graph_build(db, tmp_path):
    path = tmp_path / "law.jsonl.gz"
    path.write_bytes(gzip.compress("\n".join(json.dumps(x, ensure_ascii=False) for x in LAWS).encode("utf-8")))
    assert db_load.read_law(path) == LAWS
    store.replace_law(db_load.read_law(path))
    assert build_kg.load_law_db() == (["가법"], {("가법", "제2조의3"): "육아휴직", ("가법", "제1조"): "목적"})


def test_corpus_loads_from_build_outputs(db, tmp_path):
    reg = {"reg_id": "8", "name": "가규정", "articles": []}
    (tmp_path / "parsed").mkdir()
    (tmp_path / "kg").mkdir()
    (tmp_path / "parsed" / "8.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "kg" / "nodes.jsonl").write_text('{"id": "8", "type": "Regulation"}\n', encoding="utf-8")
    (tmp_path / "kg" / "edges.jsonl").write_text('{"src": "8", "dst": "8", "type": "T"}\n', encoding="utf-8")
    assert db_load.load_corpus(tmp_path) == (1, 1, 1)
    assert store.regulations() == {"8": reg} and store.graph()[1] == [{"src": "8", "dst": "8", "type": "T"}]


def test_missing_build_output_stops_before_touching_db(db, tmp_path):
    store.replace_corpus([{"reg_id": "9", "name": "남는규정"}], [], [])
    with pytest.raises(SystemExit, match="build_kg.py"):
        db_load.load_corpus(tmp_path)
    assert list(store.regulations()) == ["9"]
