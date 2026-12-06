import json
import os
from urllib.request import Request, urlopen

from knowledge_chunks import read_chunks


def embed_chunks(chunks, model):
    if not chunks:
        raise ValueError("No knowledge chunks were found.")

    passages = [
        f"search_document: {chunk['title']}\n{chunk['chunk_text']}"
        for chunk in chunks
    ]
    body = {"model": model, "input": passages, "truncate": False}
    url = os.environ["OLLAMA_URL"].rstrip("/") + "/api/embed"
    request = Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    with urlopen(request, timeout=180) as response:
        vectors = json.load(response)["embeddings"]

    if len(vectors) != len(chunks):
        raise ValueError(f"Expected {len(chunks)} embeddings, received {len(vectors)}.")

    return vectors


if __name__ == "__main__":
    chunks = list(read_chunks())
    model = os.getenv("EMBEDDING_MODEL", "nomic-embed-text:latest")
    vectors = embed_chunks(chunks, model)
    dimensions = sorted({len(vector) for vector in vectors})

    print("Model:", model)
    print("Chunks:", len(chunks))
    print("Embeddings:", len(vectors))
    print("Dimensions found:", dimensions)