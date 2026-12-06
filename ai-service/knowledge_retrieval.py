import json
import os
import sys
from urllib.request import Request, urlopen

import psycopg
from psycopg.rows import dict_row


def retrieve_chunks(query: str, limit: int = 3):
    query = query.strip()
    if not query:
        raise ValueError("Enter a search query.")
    if not 1 <= limit <= 10:
        raise ValueError("Choose a limit between 1 and 10.")

    model = os.getenv("EMBEDDING_MODEL", "nomic-embed-text:latest")
    url = os.environ["OLLAMA_URL"].rstrip("/") + "/api/embed"
    body = {
        "model": model,
        "input": f"search_query: {query}",
        "truncate": False,
    }
    request = Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=120) as response:
        vectors = json.load(response)["embeddings"]

    if len(vectors) != 1 or not vectors[0]:
        raise ValueError("Expected one nonempty query embedding.")

    vector = vectors[0]
    with psycopg.connect(connect_timeout=5, row_factory=dict_row) as conn:
        return conn.execute(
            """
            SELECT source_id, source_version, chunk_number, title,
                   source_path, chunk_text
            FROM public.knowledge_chunks
            WHERE embedding_model = %s AND vector_dims(embedding) = %s
            ORDER BY embedding <=> %s::vector, source_id, source_version, chunk_number
            LIMIT %s
            """,
            (model, len(vector), json.dumps(vector, allow_nan=False), limit),
        ).fetchall()


if __name__ == "__main__":
    results = retrieve_chunks(" ".join(sys.argv[1:]))
    print(json.dumps(results, indent=2))