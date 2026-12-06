CREATE TABLE IF NOT EXISTS knowledge_chunks (
    source_id TEXT NOT NULL,
    source_version INTEGER NOT NULL CHECK (source_version > 0),
    chunk_number INTEGER NOT NULL CHECK (chunk_number >= 1),
    source_type TEXT NOT NULL,
    title TEXT NOT NULL,
    source_path TEXT NOT NULL,
    chunk_text TEXT NOT NULL CHECK (btrim(chunk_text) <> ''),
    embedding_model TEXT NOT NULL,
    embedding VECTOR NOT NULL,
    PRIMARY KEY (source_id, source_version, chunk_number, embedding_model)
);