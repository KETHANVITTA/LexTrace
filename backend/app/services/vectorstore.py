"""Embedding storage and semantic scoring.

local     embeddings are JSON on the chunk rows; brute-force cosine (fine for one document at a time).
pinecone  vectors live in a Pinecone index, one namespace per document ("doc-<id>").
"""

from functools import lru_cache

import numpy as np

from ..config import get_settings
from ..models import DocumentChunk
from .embeddings import get_embedder


@lru_cache
def _pinecone_index():
    from pinecone import Pinecone

    s = get_settings()
    return Pinecone(api_key=s.pinecone_api_key).Index(s.pinecone_index)


def _ns(document_id: int) -> str:
    return f"doc-{document_id}"


def index_chunks(document_id: int, chunks: list[DocumentChunk]) -> None:
    """Chunks must already have ids (flush first) when using Pinecone."""
    vecs = get_embedder().embed([c.chunk_text for c in chunks])
    if get_settings().vector_backend == "pinecone":
        items = [
            {"id": str(c.id), "values": v.tolist(), "metadata": {"page": c.page_number or 0}} for c, v in zip(chunks, vecs, strict=True)
        ]
        for i in range(0, len(items), 100):
            _pinecone_index().upsert(vectors=items[i : i + 100], namespace=_ns(document_id))
        return
    for c, v in zip(chunks, vecs, strict=True):
        c.embedding = v.tolist()


def semantic_scores(document_id: int, query: str, chunks: list[DocumentChunk]) -> list[float]:
    """Cosine similarity of the query to each chunk, aligned with `chunks`."""
    qv = get_embedder().embed([query])[0]
    if get_settings().vector_backend == "pinecone":
        res = _pinecone_index().query(vector=qv.tolist(), top_k=max(len(chunks), 1), namespace=_ns(document_id))
        found = {
            int(m["id"] if isinstance(m, dict) else m.id): float(m["score"] if isinstance(m, dict) else m.score) for m in res["matches"]
        }
        return [found.get(c.id, 0.0) for c in chunks]
    matrix = np.asarray([c.embedding or [0.0] * len(qv) for c in chunks], dtype=np.float32)
    return (matrix @ qv).tolist()  # vectors are L2-normalised: dot product == cosine


def delete_document_vectors(document_id: int) -> None:
    if get_settings().vector_backend == "pinecone":
        _pinecone_index().delete(delete_all=True, namespace=_ns(document_id))
