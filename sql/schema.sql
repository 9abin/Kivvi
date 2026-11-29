-- 검토 화면의 데이터. src/core/store.py가 읽고 쓴다.
-- 새 볼륨은 컨테이너가 처음 뜰 때, 이미 있는 DB는 scripts/db_load.py가 실행한다 (여러 번 실행해도 된다).
-- 읽어 온 값의 키 순서가 파일과 같아야 해서 jsonb 대신 json을 쓴다.

CREATE EXTENSION IF NOT EXISTS vector;

-- 규정 원문
CREATE TABLE IF NOT EXISTS documents (
    reg_id      text PRIMARY KEY,
    name        text NOT NULL,
    hierarchy   text,
    revised     text,
    source_url  text,
    record      json NOT NULL                 -- 파싱 결과 전체 (조 · 항 · 부칙 · 별표)
);

CREATE TABLE IF NOT EXISTS chunks (
    seq         integer PRIMARY KEY,
    id          text NOT NULL UNIQUE,
    reg_id      text NOT NULL REFERENCES documents (reg_id) ON DELETE CASCADE,
    article_id  text NOT NULL,
    hang        integer NOT NULL,
    text        text NOT NULL,
    data        json NOT NULL,
    embedding   vector NOT NULL               -- 길이는 임베딩 모델에 따른다. 청크가 적어 근사 색인 없이 전부 비교한다
);

CREATE TABLE IF NOT EXISTS vector_index (
    id          boolean PRIMARY KEY DEFAULT true CHECK (id),   -- 색인은 한 번에 하나
    meta        json NOT NULL
);

-- 규정 관계 (지식 그래프). seq는 만든 순서
CREATE TABLE IF NOT EXISTS kg_node (
    seq         integer PRIMARY KEY,
    id          text NOT NULL UNIQUE,
    type        text NOT NULL,
    data        json NOT NULL
);

CREATE TABLE IF NOT EXISTS kg_edge (
    seq         integer PRIMARY KEY,
    src         text NOT NULL,
    dst         text NOT NULL,
    type        text NOT NULL,
    data        json NOT NULL
);
CREATE INDEX IF NOT EXISTS kg_edge_src ON kg_edge (src);
CREATE INDEX IF NOT EXISTS kg_edge_dst ON kg_edge (dst);

-- 법령: 지식 그래프의 법령 · 법령 조 노드에 쓰는 제목과 조문 경로
CREATE TABLE IF NOT EXISTS law_documents (
    seq         integer PRIMARY KEY,
    id          text NOT NULL UNIQUE,
    title       text
);

CREATE TABLE IF NOT EXISTS law_chunks (
    seq         integer PRIMARY KEY,
    document_id text NOT NULL REFERENCES law_documents (id) ON DELETE CASCADE,
    path        text
);

-- 검토 기록. 규정을 다시 적재해도 남도록 documents를 참조하지 않는다
CREATE TABLE IF NOT EXISTS changeset (
    id          text PRIMARY KEY,
    reg_id      text NOT NULL,
    draft       json NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS review (
    changeset_id text PRIMARY KEY REFERENCES changeset (id) ON DELETE CASCADE,
    saved_at     text NOT NULL,
    regulation   text NOT NULL,
    article      text NOT NULL,
    before_text  text NOT NULL,
    after_text   text NOT NULL,
    total        integer NOT NULL,
    done         integer NOT NULL
);

CREATE TABLE IF NOT EXISTS impact (
    changeset_id text NOT NULL REFERENCES review (changeset_id) ON DELETE CASCADE,
    position     integer NOT NULL,
    candidate_id text NOT NULL,
    regulation   text NOT NULL,
    label        text NOT NULL,
    title        text NOT NULL,
    reason       text NOT NULL,
    done         boolean NOT NULL,
    note         text NOT NULL,
    badge        text NOT NULL,
    quote        text NOT NULL,
    text         text NOT NULL,
    PRIMARY KEY (changeset_id, position)
);
