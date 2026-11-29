"""PostgreSQL + pgvector 접근. 검토 화면과 적재 스크립트가 DB를 읽고 쓰는 곳은 여기뿐이다 (표 정의: sql/schema.sql).

접속 주소는 환경 변수 KIVVI_DB_URL, 없으면 docker-compose.yml이 띄우는 로컬 DB.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from psycopg.types.json import Json

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_URL = "postgresql://kivvi:kivvi@127.0.0.1:5433/kivvi"
ITEM_KEYS = ("id", "regulation", "label", "title", "reason", "done", "note", "badge", "quote", "text")


class StoreError(Exception):
    """DB를 쓸 수 없다. 메시지는 화면에 그대로 보인다 (접속 비밀번호를 담지 않는다)."""


def url() -> str:
    return os.environ.get("KIVVI_DB_URL") or DEFAULT_URL


def connect() -> psycopg.Connection:
    """with 블록이 정상으로 끝나면 커밋하고 닫는다."""
    try:
        # Windows에서 GSS 암호화 협상으로 접속이 멈추는 경우가 있어 끈다
        return psycopg.connect(url(), connect_timeout=5, gssencmode="disable")
    except psycopg.OperationalError:
        raise StoreError("DB에 연결할 수 없습니다. docker compose up -d 로 DB를 켠 뒤 다시 시도해 주세요.") from None


def _rows(sql: str, *args) -> list[tuple]:
    with connect() as con:
        return con.execute(sql, args).fetchall()


def _insert(con: psycopg.Connection, sql: str, rows: list[tuple]) -> None:
    with con.cursor() as cur:
        cur.executemany(sql, rows)


def init_schema() -> None:
    with connect() as con:
        con.execute((ROOT / "sql" / "schema.sql").read_text(encoding="utf-8"))


# ---- 규정 원문 · 관계 ------------------------------------------------------------------

def replace_corpus(regs: list[dict], nodes: list[dict], edges: list[dict]) -> None:
    """규정과 지식 그래프를 통째로 바꾼다. 임베딩은 옛 본문의 것이라 함께 지운다. 검토 기록은 그대로 둔다."""
    with connect() as con:
        for table in ("vector_index", "chunks", "documents", "kg_node", "kg_edge"):
            con.execute(f"DELETE FROM {table}")
        _insert(con, "INSERT INTO documents VALUES (%s,%s,%s,%s,%s,%s)",
                [(r["reg_id"], r["name"], r.get("hierarchy"), r.get("revised"), r.get("source_url"), Json(r)) for r in regs])
        _insert(con, "INSERT INTO kg_node VALUES (%s,%s,%s,%s)", [(i, n["id"], n["type"], Json(n)) for i, n in enumerate(nodes)])
        _insert(con, "INSERT INTO kg_edge VALUES (%s,%s,%s,%s,%s)",
                [(i, e["src"], e["dst"], e["type"], Json(e)) for i, e in enumerate(edges)])


def regulation(reg_id: str) -> dict | None:
    rows = _rows("SELECT record FROM documents WHERE reg_id = %s", reg_id)
    return rows[0][0] if rows else None


def regulations() -> dict[str, dict]:
    """고유번호 순 (파일에서 읽던 순서와 같다)."""
    return {k: v for k, v in _rows('SELECT reg_id, record FROM documents ORDER BY reg_id COLLATE "C"')}


def regulation_names() -> list[dict]:
    return [{"reg_id": k, "name": n} for k, n in _rows('SELECT reg_id, name FROM documents ORDER BY reg_id COLLATE "C"')]


def graph() -> tuple[dict[str, dict], list[dict]]:
    """(노드 {id: 속성}, 선 목록). impact_view.ImpactContext.from_parts에 그대로 넣는다."""
    with connect() as con:
        nodes = con.execute("SELECT data FROM kg_node ORDER BY seq").fetchall()
        edges = con.execute("SELECT data FROM kg_edge ORDER BY seq").fetchall()
    return {n["id"]: {k: v for k, v in n.items() if k != "id"} for (n,) in nodes}, [e for (e,) in edges]


# ---- 법령 --------------------------------------------------------------------------

def replace_law(laws: list[dict]) -> None:
    """laws: [{"id", "title", "paths": [조문 경로]}]"""
    chunks = [(law["id"], path) for law in laws for path in law["paths"]]
    with connect() as con:
        con.execute("DELETE FROM law_documents")
        _insert(con, "INSERT INTO law_documents VALUES (%s,%s,%s)", [(i, law["id"], law["title"]) for i, law in enumerate(laws)])
        _insert(con, "INSERT INTO law_chunks VALUES (%s,%s,%s)", [(i, d, p) for i, (d, p) in enumerate(chunks)])


def law_rows() -> tuple[dict[str, str], list[tuple[str, str]]]:
    """({법령 id: 제목}, [(법령 id, 조문 경로)])"""
    with connect() as con:
        titles = con.execute("SELECT id, title FROM law_documents ORDER BY seq").fetchall()
        chunks = con.execute("SELECT document_id, path FROM law_chunks ORDER BY seq").fetchall()
    return {i: t for i, t in titles if t}, chunks


# ---- 의미 검색 색인 -------------------------------------------------------------------

def _vector(v) -> str:
    return "[" + ",".join(repr(float(x)) for x in v) + "]"


def replace_chunks(chunks: list[dict], vecs, meta: dict) -> None:
    """search.vectors.build_chunks의 청크와 정규화한 임베딩. meta: 모델 이름 등 질의를 같은 방식으로 만들 정보."""
    with connect() as con:
        con.execute("DELETE FROM chunks")
        con.execute("DELETE FROM vector_index")
        _insert(con, "INSERT INTO chunks VALUES (%s,%s,%s,%s,%s,%s,%s,%s::vector)",
                [(i, c["id"], c["reg_id"], c["article_id"], c["hang"], c["text"], Json(c), _vector(v))
                 for i, (c, v) in enumerate(zip(chunks, vecs, strict=True))])
        con.execute("INSERT INTO vector_index (meta) VALUES (%s)", (Json(meta),))


def index_meta() -> dict | None:
    rows = _rows("SELECT meta FROM vector_index")
    return rows[0][0] if rows else None


class PgIndex:
    """pgvector 의미 검색. 벡터가 정규화돼 있어 내적 순서가 코사인 순서다. <#>는 내적에 음수를 붙인 값."""

    def chunks(self) -> list[dict]:
        """색인한 청크 전부, 넣은 순서대로 (키워드 검색용)."""
        return [c for (c,) in _rows("SELECT data FROM chunks ORDER BY seq")]

    def search(self, qvec, reg_id: str | None = None, k: int = 5) -> list[tuple[float, dict]]:
        q = _vector(qvec)
        rows = _rows("SELECT -(embedding <#> %s::vector), data FROM chunks WHERE %s::text IS NULL OR reg_id = %s "
                     "ORDER BY embedding <#> %s::vector, seq LIMIT %s", q, reg_id, reg_id, q, k)
        return [(float(score), chunk) for score, chunk in rows]


# ---- 검토 기록 ------------------------------------------------------------------------

def save_draft(draft: dict) -> None:
    with connect() as con:
        con.execute("INSERT INTO changeset (id, reg_id, draft) VALUES (%s,%s,%s)", (draft["id"], draft["reg_id"], Json(draft)))


def draft_exists(cid: str) -> bool:
    return bool(_rows("SELECT 1 FROM changeset WHERE id = %s", cid))


def save_review(record: dict) -> None:
    """record: web_edit.save_review가 만드는 모양. 같은 번호를 다시 저장하면 바꾼다."""
    cid = record["id"]
    with connect() as con:
        con.execute("DELETE FROM review WHERE changeset_id = %s", (cid,))
        con.execute("INSERT INTO review VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (cid, record["saved_at"], record["regulation"], record["article"], record["before"], record["after"],
                     record["total"], record["done"]))
        _insert(con, "INSERT INTO impact VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                [(cid, i, *(it[k] for k in ITEM_KEYS)) for i, it in enumerate(record["items"])])


def reviews() -> list[dict]:
    """저장한 검토 목록, 최근 것부터."""
    keys = ("id", "saved_at", "regulation", "article", "total", "done")
    rows = _rows("SELECT changeset_id, saved_at, regulation, article, total, done FROM review ORDER BY saved_at DESC, changeset_id")
    return [dict(zip(keys, r)) for r in rows]


def review(cid: str) -> dict | None:
    with connect() as con:
        head = con.execute("SELECT saved_at, regulation, article, before_text, after_text, total, done FROM review "
                           "WHERE changeset_id = %s", (cid,)).fetchone()
        if not head:
            return None
        items = con.execute("SELECT candidate_id, regulation, label, title, reason, done, note, badge, quote, text FROM impact "
                            "WHERE changeset_id = %s ORDER BY position", (cid,)).fetchall()
    return {"id": cid, **dict(zip(("saved_at", "regulation", "article", "before", "after", "total", "done"), head)),
            "items": [dict(zip(ITEM_KEYS, r)) for r in items]}


def delete_review(cid: str) -> bool:
    """저장한 검토만 지운다. 분석 초안(changeset)은 남긴다."""
    with connect() as con:
        return con.execute("DELETE FROM review WHERE changeset_id = %s", (cid,)).rowcount == 1
