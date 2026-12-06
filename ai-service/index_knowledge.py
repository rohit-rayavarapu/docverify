import json
import os

import psycopg

from knowledge_chunks import read_chunks
from knowledge_embeddings import embed_chunks


def main():
    model = os.getenv("EMBEDDING_MODEL", "nomic-embed-text:latest")
    chunks = list(read_chunks())
    vectors = embed_chunks(chunks, model)

    rows = []
    for chunk, vector in zip(chunks, vectors, strict=True):
        if not vector:
            raise ValueError(f"Empty embedding for {chunk['source_id']}")
        rows.append({
            **chunk,
            "embedding_model": model,
            "embedding": json.dumps(vector, allow_nan=False),
        })

    with psycopg.connect(connect_timeout=10) as conn:
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO public.knowledge_chunks (
                    source_id, source_version, chunk_number, source_type,
                    title, source_path, chunk_text, embedding_model, embedding
                ) VALUES (
                    %(source_id)s, %(source_version)s, %(chunk_number)s,
                    %(source_type)s, %(title)s, %(source_path)s,
                    %(chunk_text)s, %(embedding_model)s, %(embedding)s::vector
                )
                ON CONFLICT (source_id, source_version, chunk_number, embedding_model)
                DO UPDATE SET
                    source_type = EXCLUDED.source_type,
                    title = EXCLUDED.title,
                    source_path = EXCLUDED.source_path,
                    chunk_text = EXCLUDED.chunk_text,
                    embedding = EXCLUDED.embedding
                """,
                rows,
            )

    print(f"Indexed {len(rows)} chunks using {model}")


if __name__ == "__main__":
    main()