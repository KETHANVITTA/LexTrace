from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import accessible_document, current_user, require
from ..models import Document, DocumentAccess, User
from ..permissions import SHAREABLE_TO
from ..presenters import document_out
from ..schemas import AccessOut, DocumentOut, ShareIn
from ..services import audit, storage, vectorstore
from ..services.ingest import ingest_document

router = APIRouter(prefix="/api/documents", tags=["documents"])

# Magic bytes: don't trust the filename or client-sent content type alone.
_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"  # DOCX is a zip container


@router.get("", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = select(Document).order_by(Document.created_at.desc())
    if user.role != "admin":
        owned = Document.owner_id == user.id
        if user.role in SHAREABLE_TO:
            shared = select(DocumentAccess.document_id).where(DocumentAccess.user_id == user.id)
            q = q.where(or_(owned, Document.id.in_(shared)))
        else:
            q = q.where(owned)
    return [document_out(d, user) for d in db.scalars(q)]


@router.post("", response_model=DocumentOut, status_code=201)
def upload_document(
    request: Request,
    file: UploadFile = File(...),
    document_type: str | None = Form(None),
    counterparty: str | None = Form(None),
    effective_date: str | None = Form(None),
    jurisdiction: str | None = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(require("upload")),
):
    s = get_settings()
    name = Path(file.filename or "document").name
    ext = Path(name).suffix.lower().lstrip(".")
    if ext not in ("pdf", "docx"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload a PDF or DOCX file")

    # A plain `def` endpoint runs in FastAPI's thread pool. It must stay synchronous: it does blocking database and
    # extraction work, and doing that inside `async def` stalls the whole event loop under concurrent uploads.
    data = file.file.read(s.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File is larger than {s.max_upload_mb} MB")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File is empty")
    magic_ok = data.startswith(_PDF_MAGIC) if ext == "pdf" else data.startswith(_ZIP_MAGIC)
    if not magic_ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"This file isn't a valid {ext.upper()}")

    store = storage.get_storage()
    key = storage.new_key(ext)
    store.put(key, data)
    doc = Document(
        name=name,
        file_path=key,
        file_type=ext,
        owner_id=user.id,
        status="processing",
        document_type=document_type,
        counterparty=counterparty,
        effective_date=effective_date,
        jurisdiction=jurisdiction,
    )
    db.add(doc)
    db.commit()
    audit.record(db, "doc_upload", user.id, doc.id, {"file_type": ext, "bytes": len(data), "mode": s.ingest_mode}, request)

    if s.ingest_mode == "celery":
        from ..worker import ingest as ingest_task

        ingest_task.delay(doc.id)  # the UI polls GET /api/documents until status is ready or failed
        db.refresh(doc)
        return document_out(doc, user)

    doc = ingest_document(db, doc.id)
    if doc.status == "failed":  # synchronous callers get an immediate, specific error
        message = doc.error or "Could not read this file"
        store.delete(key)
        db.delete(doc)
        db.commit()
        raise HTTPException(422, message)
    return document_out(doc, user)


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    doc = accessible_document(db, user, document_id, request)
    audit.record(db, "doc_view", user.id, doc.id, request=request)
    return document_out(doc, user)


@router.get("/{document_id}/file")
def download_document(document_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require("download"))):
    doc = accessible_document(db, user, document_id, request)
    store = storage.get_storage()
    if not store.exists(doc.file_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The stored file is missing")
    audit.record(db, "doc_download", user.id, doc.id, request=request)
    media = "application/pdf" if doc.file_type == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(
        store.get(doc.file_path), media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.name)}"}
    )


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require("delete"))):
    doc = accessible_document(db, user, document_id, request)
    if doc.owner_id != user.id and user.role != "admin":
        audit.record(db, "permission_denied", user.id, doc.id, {"permission": "delete_not_owner"}, request)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can delete a document")
    storage.get_storage().delete(doc.file_path)
    vectorstore.delete_document_vectors(doc.id)
    doc_id = doc.id
    db.delete(doc)
    db.commit()
    audit.record(db, "doc_delete", user.id, doc_id, request=request)


# ---- sharing -------------------------------------------------------------------------------


def _owned(db: Session, user: User, document_id: int, request: Request) -> Document:
    doc = accessible_document(db, user, document_id, request)
    if doc.owner_id != user.id and user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can manage access")
    return doc


@router.get("/{document_id}/access", response_model=list[AccessOut])
def list_access(document_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require("share"))):
    doc = _owned(db, user, document_id, request)
    rows = db.execute(
        select(DocumentAccess, User).join(User, User.id == DocumentAccess.user_id).where(DocumentAccess.document_id == doc.id)
    ).all()
    return [AccessOut(user_id=u.id, email=u.email, role=u.role, access_level=a.access_level) for a, u in rows]


@router.post("/{document_id}/access", response_model=AccessOut, status_code=201)
def grant_access(document_id: int, body: ShareIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require("share"))):
    doc = _owned(db, user, document_id, request)
    target = db.scalar(select(User).where(User.email == body.email.lower()))
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No account with that email")
    if target.id == doc.owner_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That person already owns this document")
    if target.role not in SHAREABLE_TO:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Clients can only see documents they own")
    grant = db.scalar(select(DocumentAccess).where(DocumentAccess.document_id == doc.id, DocumentAccess.user_id == target.id))
    if not grant:
        grant = DocumentAccess(document_id=doc.id, user_id=target.id, access_level="read")
        db.add(grant)
        db.commit()
    audit.record(db, "access_granted", user.id, doc.id, {"grantee_id": target.id}, request)
    return AccessOut(user_id=target.id, email=target.email, role=target.role, access_level=grant.access_level)


@router.delete("/{document_id}/access/{user_id}", status_code=204)
def revoke_access(document_id: int, user_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require("share"))):
    doc = _owned(db, user, document_id, request)
    grant = db.scalar(select(DocumentAccess).where(DocumentAccess.document_id == doc.id, DocumentAccess.user_id == user_id))
    if grant:
        db.delete(grant)
        db.commit()
        audit.record(db, "access_revoked", user.id, doc.id, {"grantee_id": user_id}, request)
