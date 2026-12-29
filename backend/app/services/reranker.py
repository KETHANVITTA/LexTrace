"""Optional cross-encoder reranking (pip install sentence-transformers).
Returns scores in 0-1 (sigmoid of the model logit)."""

import math
from functools import lru_cache

from ..config import get_settings


@lru_cache
def _model():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(get_settings().reranker_model)


def rerank_scores(query: str, texts: list[str]) -> list[float]:
    logits = _model().predict([(query, t) for t in texts])
    return [1 / (1 + math.exp(-float(x))) for x in logits]
