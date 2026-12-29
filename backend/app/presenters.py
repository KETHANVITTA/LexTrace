"""Turns ORM rows into API responses, applying role-based redaction."""

from sqlalchemy import select

from .models import AnswerFeedback, Conversation, Document, Query, User
from .permissions import REDACTED_ROLES, can
from .schemas import ConversationOut, DocumentOut, FeedbackOut, QueryOut, SourceOut, UserOut, VerificationOut
from .services.rag import citation_label
from .services.redaction import redact_text


def user_out(u: User) -> UserOut:
    return UserOut(
        id=u.id, email=u.email, role=u.role, can_upload=can(u.role, "upload"), can_share=can(u.role, "share"), is_admin=can(u.role, "admin")
    )


def _party_names(doc: Document) -> list[str]:
    return [n for n in [doc.counterparty, *(doc.parties or [])] if n]


def document_out(doc: Document, user: User) -> DocumentOut:
    out = DocumentOut.model_validate(doc)
    out.is_owner = doc.owner_id == user.id
    if user.role in REDACTED_ROLES:
        out.counterparty = "[redacted]" if doc.counterparty else None
    return out


def query_out(q: Query, doc: Document, user: User, feedback=None) -> QueryOut:
    redact = user.role in REDACTED_ROLES
    names = _party_names(doc)
    fix = (lambda t: redact_text(t, names)) if redact else (lambda t: t)
    chk = q.hallucination_check or {}
    return QueryOut(
        id=q.id,
        user_query=fix(q.user_query),
        llm_response=fix(q.llm_response),
        status=q.status,
        confidence_score=q.confidence_score,
        retrieval_quality=q.retrieval_quality,
        latency_ms=q.latency_ms,
        created_at=q.created_at,
        sources=[
            SourceOut(
                chunk_id=s.chunk_id,
                relevance_score=s.relevance_score,
                page_number=s.page_number,
                section_header=s.section_header,
                citation=citation_label(s.page_number, s.section_header),
                quote=fix(s.quote),
                cited=s.cited,
            )
            for s in q.sources
        ],
        my_feedback=FeedbackOut(query_id=q.id, rating=feedback.rating, comment=feedback.comment) if feedback else None,
        verification=VerificationOut(
            **{k: [fix(str(x)) if isinstance(x, str) else x for x in chk.get(k, [])] for k in VerificationOut.model_fields}
        ),
    )


def conversation_out(c: Conversation, doc: Document, user: User, db=None) -> ConversationOut:
    mine: dict[int, AnswerFeedback] = {}
    if db is not None and c.queries:
        rows = db.scalars(
            select(AnswerFeedback).where(AnswerFeedback.user_id == user.id, AnswerFeedback.query_id.in_([q.id for q in c.queries]))
        )
        mine = {f.query_id: f for f in rows}
    return ConversationOut(
        id=c.id, document_id=c.document_id, title=c.title, queries=[query_out(q, doc, user, mine.get(q.id)) for q in c.queries]
    )
