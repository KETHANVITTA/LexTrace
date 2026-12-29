"""Post-generation validation: is every claim in the answer backed by the retrieved context?

Checks
  support   each sentence shares enough meaningful words with the source(s) it cites
  citations every [n] points at a real source; uncited sentences earn only partial credit
  quotes    every "quoted passage" appears (near-)verbatim in a cited source
  numbers   every figure (amounts, percentages, counts) appears in the context

confidence = 0.6*support + 0.2*quotes + 0.2*numbers, capped at 0.6 if any quote, number or
citation fails. Below LOW_CONFIDENCE_THRESHOLD (0.75) the answer is flagged to the user.

This is a lexical grounding check. It catches fabricated figures, quotes and citations, but it
cannot prove that a paraphrase is *semantically* faithful (e.g. "may" vs "must"). Keep a human in the loop.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from ..config import get_settings
from .text_utils import sentences, tokens

NO_ANSWER = "The document excerpts I retrieved don't answer this."

_CITE = re.compile(r"\[(\d+)\]")
_QUOTE = re.compile(r"[\"“]([^\"”]{8,}?)[\"”]")
_NUMBER = re.compile(r"(?<![\w.])\$?\d[\d,]*(?:\.\d+)?%?")
_SUPPORT_MIN = 0.6
_UNCITED_MIN = 0.8
_QUOTE_MIN = 0.9


@dataclass
class Validation:
    confidence: float
    low_confidence: bool
    cited_ids: list[int] = field(default_factory=list)
    unsupported_sentences: list[str] = field(default_factory=list)
    uncited_sentences: list[str] = field(default_factory=list)
    unverified_quotes: list[str] = field(default_factory=list)
    ungrounded_numbers: list[str] = field(default_factory=list)
    invalid_citations: list[int] = field(default_factory=list)
    components: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _quote_found(quote: str, texts: list[str]) -> bool:
    q = tokens(quote, drop_stop=False)
    if not q:
        return True
    for t in texts:
        c = tokens(t, drop_stop=False)
        m = SequenceMatcher(None, q, c, autojunk=False).find_longest_match(0, len(q), 0, len(c))
        if m.size / len(q) >= _QUOTE_MIN:
            return True
    return False


def _clean_number(n: str) -> str:
    return n.replace(",", "").lstrip("$").rstrip("%").rstrip(".")


def validate(answer: str, source_texts: list[str]) -> Validation:
    thr = get_settings().low_confidence_threshold
    if answer.strip() == NO_ANSWER:
        return Validation(1.0, False, components={"no_answer": True})

    all_ctx_tokens = set()
    src_tokens = [set(tokens(t)) for t in source_texts]
    for st in src_tokens:
        all_ctx_tokens |= st
    ctx_numbers = {_clean_number(n) for t in source_texts for n in _NUMBER.findall(t)}

    v = Validation(0.0, True)
    cited: set[int] = set()
    sent_scores: list[float] = []

    for sent in sentences(answer):
        ids = [int(i) for i in _CITE.findall(sent)]
        bad = [i for i in ids if not 1 <= i <= len(source_texts)]
        v.invalid_citations += bad
        valid = [i for i in ids if i not in bad]
        cited.update(valid)
        words = set(tokens(_CITE.sub(" ", sent)))
        if len(words) < 3:  # connective filler such as "See below."
            continue
        pool = set().union(*(src_tokens[i - 1] for i in valid)) if valid else all_ctx_tokens
        overlap = len(words & pool) / len(words)
        if valid and overlap >= _SUPPORT_MIN:
            sent_scores.append(1.0)
        elif not valid and overlap >= _UNCITED_MIN:
            sent_scores.append(0.5)
            v.uncited_sentences.append(sent)
        else:
            sent_scores.append(0.0)
            v.unsupported_sentences.append(sent)

    quotes = [q.strip() for q in _QUOTE.findall(answer)]
    for q in quotes:
        ids = {int(i) for i in _CITE.findall(answer)} & set(range(1, len(source_texts) + 1))
        pool_texts = [source_texts[i - 1] for i in ids] or source_texts
        if not _quote_found(q, pool_texts):
            v.unverified_quotes.append(q)

    for n in _NUMBER.findall(_CITE.sub(" ", answer)):
        if _clean_number(n) not in ctx_numbers:
            v.ungrounded_numbers.append(n)

    support = sum(sent_scores) / len(sent_scores) if sent_scores else 0.0
    quote_score = 1 - len(v.unverified_quotes) / len(quotes) if quotes else 1.0
    nums = _NUMBER.findall(_CITE.sub(" ", answer))
    num_score = 1 - len(v.ungrounded_numbers) / len(nums) if nums else 1.0

    conf = 0.6 * support + 0.2 * quote_score + 0.2 * num_score
    if v.unverified_quotes or v.ungrounded_numbers or v.invalid_citations:
        conf = min(conf, 0.6)
    v.confidence = round(conf, 3)
    v.low_confidence = v.confidence < thr
    v.cited_ids = sorted(cited)
    v.components = {"support": round(support, 3), "quotes": round(quote_score, 3), "numbers": round(num_score, 3)}
    return v


def best_passage(chunk_text: str, focus: str, max_chars: int = 420) -> str:
    """Pick the 1-3 consecutive sentences of a chunk that best match `focus` (question + answer)."""
    sents = sentences(chunk_text) or [chunk_text]
    f = set(tokens(focus))
    if not f:
        return chunk_text[:max_chars]
    scores = [len(f & set(tokens(s))) / (len(f) or 1) for s in sents]
    i = max(range(len(sents)), key=lambda k: scores[k])
    lo, hi = i, i
    text = sents[i]
    # widen to neighbours while it helps and fits
    for _ in range(2):
        cand = [(lo - 1, scores[lo - 1]) if lo > 0 else None, (hi + 1, scores[hi + 1]) if hi + 1 < len(sents) else None]
        cand = [c for c in cand if c and c[1] > 0]
        if not cand:
            break
        j, _s = max(cand, key=lambda c: c[1])
        new = (sents[j] + " " + text) if j < lo else (text + " " + sents[j])
        if len(new) > max_chars:
            break
        text = new
        lo, hi = min(lo, j), max(hi, j)
    return normalize_ws(text)[:max_chars]


def normalize_ws(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()
