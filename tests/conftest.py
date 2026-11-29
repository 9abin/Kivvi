"""DB가 필요한 테스트의 공통 준비. 켜져 있는 Kivvi DB 서버에 시험용 DB(kivvi_test)를 만들어 쓰고, 서버가 없으면 건너뛴다."""
import psycopg
import pytest

from core import store

TABLES = "documents, chunks, vector_index, kg_node, kg_edge, law_documents, law_chunks, changeset, review, impact"


@pytest.fixture
def db(monkeypatch):
    base = store.url()
    try:
        with psycopg.connect(base, connect_timeout=3, autocommit=True) as con:
            if not con.execute("select 1 from pg_database where datname = 'kivvi_test'").fetchone():
                con.execute("create database kivvi_test")
    except psycopg.OperationalError:
        pytest.skip("DB 서버가 꺼져 있음 (docker compose up -d)")
    monkeypatch.setenv("KIVVI_DB_URL", base.rsplit("/", 1)[0] + "/kivvi_test")
    store.init_schema()
    with store.connect() as con:
        con.execute(f"truncate {TABLES} cascade")
