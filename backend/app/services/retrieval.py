"""Hybrid retrieval with an explicit relevance score.

1. Semantic: cosine similarity of query and chunk embeddings.
2. Lexical: BM25 rank, plus IDF-weighted *coverage* (share of the query's meaningful
   terms that appear in the chunk), which is a calibrated 0-1 number.
3. Candidates are fused with reciprocal-rank fusion, optionally reranked by a cross-encoder.
4. relevance = cross-encoder score if enabled, else max(semantic cosine, coverage).
   If the best relevance is below MIN_RELEVANCE the caller refuses to answer.
"""

import math
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import DocumentChunk
from . import reranker, vectorstore
from .text_utils import tokens


@dataclass
class Hit:
    chunk: DocumentChunk
    score: float  # final 0-1 relevance
    semantic: float = 0.0
    lexical: float = 0.0
    bm25: float = 0.0
    extra: dict = field(default_factory=dict)


@dataclass
class Retrieval:
    hits: list[Hit]
    best: float
    accepted: bool


def _bm25(query_terms: list[str], docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> tuple[list[float], dict[str, float], Counter]:
    n = len(docs)
    avg = (sum(len(d) for d in docs) / n) or 1.0
    df: Counter = Counter()
    for d in docs:
        df.update(set(d))
    idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in set(query_terms)}
    scores = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for t in set(query_terms):
            f = tf.get(t, 0)
            if f:
                s += idf[t] * f * (k1 + 1) / (f + k1 * (1 - b + b * len(d) / avg))
        scores.append(s)
    return scores, idf, df


def _rank(values: list[float]) -> list[int]:
    order = sorted(range(len(values)), key=lambda i: -values[i])
    ranks = [0] * len(values)
    for r, i in enumerate(order):
        ranks[i] = r
    return ranks


def search(db: Session, document_id: int, query: str, top_k: int | None = None) -> Retrieval:
    s = get_settings()
    top_k = top_k or s.top_k
    chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id).order_by(DocumentChunk.chunk_index)))
    q_terms = tokens(query)
    if not chunks or not q_terms:
        return Retrieval([], 0.0, False)

    sem = vectorstore.semantic_scores(document_id, query, chunks)
    docs = [tokens(c.chunk_text) for c in chunks]
    bm, idf, df = _bm25(q_terms, docs)
    # Coverage weights: rarer terms count more, but a term absent from the whole document gets the
    # *average* weight (not a huge one) so one unmatched word can't sink an otherwise good match.
    present = [idf[t] for t in idf if df[t] > 0]
    fallback = sum(present) / len(present) if present else 1.0
    weight = {t: (idf[t] if df[t] > 0 else fallback) for t in idf}
    total_w = sum(weight.values()) or 1.0
    cov = [sum(weight[t] for t in set(q_terms) if t in set(d)) / total_w for d in docs]

    # reciprocal-rank fusion of semantic and BM25 orderings
    r_sem, r_bm = _rank(sem), _rank(bm)
    fused = [1 / (60 + r_sem[i]) + 1 / (60 + r_bm[i]) for i in range(len(chunks))]
    order = sorted(range(len(chunks)), key=lambda i: -fused[i])[: max(top_k * 3, top_k)]

    hits = [Hit(chunks[i], score=max(sem[i], cov[i], 0.0), semantic=sem[i], lexical=cov[i], bm25=bm[i]) for i in order]
    if s.reranker_backend == "cross-encoder":
        for h, sc in zip(hits, reranker.rerank_scores(query, [h.chunk.chunk_text for h in hits]), strict=True):
            h.score = sc
    hits.sort(key=lambda h: -h.score)
    hits = hits[:top_k]
    best = hits[0].score if hits else 0.0
    return Retrieval(hits, best, best >= s.min_relevance)
