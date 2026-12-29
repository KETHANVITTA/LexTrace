"""Measure retrieval and answer validation on the labelled sets in eval/data.py.

    python -m eval.run                # prints a report and writes eval/last_report.md
    EMBEDDING_BACKEND=sentence-transformers python -m eval.run    # with real semantic embeddings

Uses an in-memory SQLite database and never calls an LLM.
"""

import os
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/eval.db")
os.environ.setdefault("LLM_BACKEND", "fake")

from app.config import get_settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import Document, DocumentChunk, User  # noqa: E402
from app.services import chunking, retrieval, validation, vectorstore  # noqa: E402
from app.services.extract import Block  # noqa: E402

from .data import ANSWERABLE, DOCS, UNANSWERABLE, VALIDATION  # noqa: E402

# The sample contracts are short, so use small chunks to make retrieval a real ranking problem.
chunking.TARGET_TOKENS, chunking.MAX_TOKENS, chunking.OVERLAP_TOKENS = 110, 150, 25
THRESHOLDS = [0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6]


def build(db) -> dict[str, int]:
    user = User(email="eval@example.com", password_hash="x")
    db.add(user)
    db.flush()
    ids = {}
    for name, clauses in DOCS.items():
        blocks = []
        for heading, body in clauses:
            blocks += [Block(1, heading), Block(1, body)]
        doc = Document(name=name, file_path="-", file_type="docx", owner_id=user.id)
        db.add(doc)
        db.flush()
        rows = [
            DocumentChunk(
                document_id=doc.id,
                chunk_index=c.index,
                chunk_text=c.text,
                page_number=c.page,
                section_header=c.section,
                token_count=c.tokens,
            )
            for c in chunking.chunk_blocks(blocks)
        ]
        db.add_all(rows)
        db.flush()
        vectorstore.index_chunks(doc.id, rows)
        ids[name] = doc.id
    db.commit()
    return ids


def main() -> None:
    Base.metadata.create_all(engine)
    s = get_settings()
    lines = [
        "# Evaluation report\n",
        f"embedding backend: `{s.embedding_backend}`, reranker: `{s.reranker_backend}`, "
        f"top_k={s.top_k}, current MIN_RELEVANCE={s.min_relevance}\n",
        f"dataset: {len(ANSWERABLE)} answerable and {len(UNANSWERABLE)} unanswerable questions over {len(DOCS)} short synthetic contracts "
        f"(small, authored by the repo, so treat as a regression check, not a benchmark)\n",
    ]
    with SessionLocal() as db:
        ids = build(db)
        best_scores_ans, best_scores_un = [], []
        hit1 = hit3 = hit5 = 0
        misses = []
        for doc, q, needle in ANSWERABLE:
            r = retrieval.search(db, ids[doc], q)
            best_scores_ans.append(r.best)
            found = [needle.lower() in h.chunk.chunk_text.lower() for h in r.hits]
            hit1 += bool(found[:1] and found[0])
            hit3 += any(found[:3])
            hit5 += any(found)
            if not any(found):
                misses.append((q, round(r.best, 2)))
        for doc, q in UNANSWERABLE:
            best_scores_un.append(retrieval.search(db, ids[doc], q).best)

    n = len(ANSWERABLE)
    lines += [
        "\n## Retrieval (does a retrieved chunk contain the answer?)\n",
        "| metric | value |",
        "|---|---|",
        f"| hit@1 | {hit1}/{n} = {hit1 / n:.0%} |",
        f"| hit@3 | {hit3}/{n} = {hit3 / n:.0%} |",
        f"| hit@5 | {hit5}/{n} = {hit5 / n:.0%} |",
    ]
    if misses:
        lines += ["\nMissed questions (best relevance in brackets): " + "; ".join(f"{q} [{b}]" for q, b in misses)]

    lines += [
        "\n## Relevance threshold sweep\n",
        "Accepting a question means best relevance >= threshold. "
        "*Answerable accepted* should be high; *unanswerable refused* should be high.\n",
        "| threshold | answerable accepted | unanswerable refused |",
        "|---|---|---|",
    ]
    for t in THRESHOLDS:
        acc = sum(b >= t for b in best_scores_ans)
        ref = sum(b < t for b in best_scores_un)
        mark = "  <- current" if abs(t - s.min_relevance) < 1e-9 else ""
        lines.append(f"| {t} | {acc}/{n} = {acc / n:.0%} | {ref}/{len(UNANSWERABLE)} = {ref / len(UNANSWERABLE):.0%} |{mark}")

    cats = defaultdict(lambda: [0, 0])
    tp = fp = fn = tn = 0
    for answer, sources, should_pass, cat in VALIDATION:
        v = validation.validate(answer, sources)
        passed = not v.low_confidence
        cats[cat][1] += 1
        cats[cat][0] += passed == should_pass
        tp += (not should_pass) and (not passed)  # bad answer correctly flagged
        fn += (not should_pass) and passed  # bad answer missed
        fp += should_pass and (not passed)  # good answer wrongly flagged
        tn += should_pass and passed
    lines += [
        "\n## Answer validation (does it flag unsupported answers?)\n",
        f"flagged correctly: {tp}, missed: {fn}, good answers wrongly flagged: {fp}, good answers passed: {tn}",
        f"- recall on bad answers: {tp}/{tp + fn} = {tp / max(tp + fn, 1):.0%}",
        f"- false-alarm rate on good answers: {fp}/{fp + tn} = {fp / max(fp + tn, 1):.0%}\n",
        "| case type | correct | total |",
        "|---|---|---|",
    ]
    lines += [f"| {c} | {ok} | {tot} |" for c, (ok, tot) in cats.items()]
    report = "\n".join(lines) + "\n"
    print(report)
    Path(__file__).with_name("last_report.md").write_text(report)


if __name__ == "__main__":
    sys.exit(main())
