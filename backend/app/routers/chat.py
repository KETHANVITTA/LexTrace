from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import accessible_document, current_user, require
from ..models import Conversation, Document, User
from ..presenters import conversation_out, query_out
from ..schemas import AskIn, ConversationOut, QueryOut
from ..services import audit, llm, rag, safety

router = APIRouter(prefix="/api/documents/{document_id}", tags=["chat"])


def _get_or_create_conversation(db: Session, user: User, doc: Document) -> Conversation:
    convo = db.scalar(
        select(Conversation)
        .where(Conversation.user_id == user.id, Conversation.document_id == doc.id)
        .order_by(Conversation.created_at.desc())
    )
    if not convo:
        convo = Conversation(user_id=user.id, document_id=doc.id, title=doc.name)
        db.add(convo)
        db.commit()
    return convo


@router.get("/conversation", response_model=ConversationOut)
def get_conversation(document_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    doc = accessible_document(db, user, document_id, request)
    audit.record(db, "doc_view", user.id, doc.id, {"via": "conversation"}, request)
    return conversation_out(_get_or_create_conversation(db, user, doc), doc, user, db)


@router.post("/ask", response_model=QueryOut)
def ask(document_id: int, body: AskIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require("query"))):
    doc = accessible_document(db, user, document_id, request)
    if doc.status != "ready":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This document is still being processed" if doc.status == "processing" else "This document couldn't be processed",
        )
    clean, findings = safety.screen(body.question)
    if findings:
        audit.record(db, "injection_blocked", user.id, doc.id, {"rules": findings, "length": len(body.question)}, request)
        audit.check_injection_alert(db, user.id, request)
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "That question looks like an attempt to change how the assistant works, so it wasn't sent. "
            "Ask about the document's content instead.",
        )
    if not clean:
        raise HTTPException(422, "Enter a question")
    convo = _get_or_create_conversation(db, user, doc)
    try:
        q = rag.answer(db, convo, clean, user.id, request)
    except llm.LLMError as exc:
        audit.record(db, "llm_error", user.id, doc.id, {"error": str(exc)}, request)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"The AI service didn't respond: {exc}") from exc
    return query_out(q, doc, user)
