"""Summaries, contract comparison and answer feedback."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import accessible_document, current_user, require
from ..models import AnswerFeedback, Conversation, Document, Query, User
from ..permissions import REDACTED_ROLES
from ..schemas import CompareIn, FeedbackIn, FeedbackOut
from ..services import audit, compare, llm, redaction, summary
from ..services.clauses import split_clauses
from ..services.ingest import load_blocks

router = APIRouter(prefix="/api", tags=["analysis"])


def _redactor(doc_names: list[str], user: User):
    if user.role in REDACTED_ROLES:
        return lambda t: redaction.redact_text(t, doc_names) if isinstance(t, str) else t
    return lambda t: t


def _names(*docs: Document) -> list[str]:
    return [n for d in docs for n in [d.counterparty, *(d.parties or [])] if n]


def _ready(doc: Document) -> Document:
    if doc.status != "ready":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This document is still being processed" if doc.status == "processing" else "This document couldn't be processed",
        )
    return doc


# ---- summary ------------------------------------------------------------------------------


@router.get("/documents/{document_id}/summary")
def get_summary(document_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    doc = accessible_document(db, user, document_id, request)
    row = summary.get_cached(db, doc.id)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No summary yet. Generate one first.")
    return {"created_at": row.created_at, "model": row.model, **summary.redact_summary(row.content, _redactor(_names(doc), user))}


@router.post("/documents/{document_id}/summary")
def create_summary(document_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require("query"))):
    doc = _ready(accessible_document(db, user, document_id, request))
    try:
        row = summary.generate(db, doc)
    except llm.LLMError as exc:
        audit.record(db, "llm_error", user.id, doc.id, {"error": str(exc), "task": "summary"}, request)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"The AI service didn't respond: {exc}") from exc
    audit.record(
        db,
        "summary_generated",
        user.id,
        doc.id,
        {"obligations": len(row.content["obligations"]), "risks": len(row.content["risks"])},
        request,
    )
    return {"created_at": row.created_at, "model": row.model, **summary.redact_summary(row.content, _redactor(_names(doc), user))}


# ---- comparison ---------------------------------------------------------------------------


@router.post("/compare")
def compare_documents(body: CompareIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require("query"))):
    if body.base_id == body.revised_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose two different documents to compare")
    base = _ready(accessible_document(db, user, body.base_id, request))
    revised = _ready(accessible_document(db, user, body.revised_id, request))
    clauses_a = split_clauses(load_blocks(base)[0])
    clauses_b = split_clauses(load_blocks(revised)[0])
    rows = compare.compare_clauses(clauses_a, clauses_b)
    changes = compare.key_changes(rows)

    narrative, source = "", "rules"
    if body.ai_summary and changes:
        # The model only sees the list of detected changes, never the full documents, and may not add facts.
        prompt = (
            "Summarise these differences between two versions of a contract in 2-4 plain sentences for a lawyer. "
            "Use only the facts listed; do not add or infer anything.\n<changes>\n"
            + "\n".join(f"- {c}" for c in changes[:40])
            + "\n</changes>"
        )
        try:
            text = llm.complete("<role>You summarise contract changes accurately.</role>", prompt, 400, task="compare").strip()
            listed = " ".join(changes)
            invented = [n for n in set(__import__("re").findall(r"\d[\d,.]*", text)) if n not in listed]
            if text and not invented:
                narrative, source = text, "ai"
        except llm.LLMError:
            pass
    if not narrative:
        c = compare.counts(rows)
        narrative = (
            f"{c['modified']} clause(s) modified, {c['added']} added, {c['removed']} removed." if changes else "No differences found."
        )

    fix = _redactor(_names(base, revised), user)
    audit.record(db, "doc_compare", user.id, base.id, {"revised_id": revised.id, "changes": len(changes)}, request)
    return {
        "base": {"id": base.id, "name": base.name},
        "revised": {"id": revised.id, "name": revised.name},
        "counts": compare.counts(rows),
        "summary": fix(narrative),
        "summary_source": source,
        "key_changes": [fix(c) for c in changes],
        "rows": [
            {
                **r.to_dict(),
                "text_a": fix(r.text_a),
                "text_b": fix(r.text_b),
                "segments_a": [{**s, "text": fix(s["text"])} for s in r.segments_a],
                "segments_b": [{**s, "text": fix(s["text"])} for s in r.segments_b],
                "changes": [fix(c) for c in r.changes],
                "edits": [fix(c) for c in r.edits],
            }
            for r in rows
        ],
    }


# ---- feedback -----------------------------------------------------------------------------


def _own_query(db: Session, user: User, query_id: int, request: Request) -> Query:
    q = db.get(Query, query_id)
    convo = db.get(Conversation, q.conversation_id) if q else None
    if not q or convo.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    accessible_document(db, user, convo.document_id, request)  # access may have been revoked since
    return q


@router.put("/queries/{query_id}/feedback", response_model=FeedbackOut)
def rate_answer(query_id: int, body: FeedbackIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require("query"))):
    q = _own_query(db, user, query_id, request)
    row = db.scalar(select(AnswerFeedback).where(AnswerFeedback.query_id == q.id, AnswerFeedback.user_id == user.id))
    if not row:
        row = AnswerFeedback(query_id=q.id, user_id=user.id, rating=body.rating)
        db.add(row)
    row.rating, row.comment = body.rating, (body.comment or "").strip() or None
    db.commit()
    audit.record(db, "feedback", user.id, details={"query_id": q.id, "rating": body.rating}, request=request)
    return FeedbackOut(query_id=q.id, rating=row.rating, comment=row.comment)
