from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Document, DocumentAccess, User
from .permissions import SHAREABLE_TO, can
from .security import decode_token
from .services import audit, ratelimit

bearer = HTTPBearer(auto_error=False)


def current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    user_id = decode_token(creds.credentials) if creds else None
    user = db.get(User, user_id) if user_id else None
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue")
    ok, retry = ratelimit.hit(f"user:{user.id}", get_settings().rate_limit_per_hour)
    if not ok:
        audit.record(db, "rate_limited", user.id, request=request)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Request limit reached. Try again in {retry // 60 + 1} min.",
            headers={"Retry-After": str(retry)},
        )
    return user


def require(permission: str):
    def dep(user: User = Depends(current_user), db: Session = Depends(get_db), request: Request = None) -> User:
        if not can(user.role, permission):
            audit.record(db, "permission_denied", user.id, details={"permission": permission, "path": request.url.path}, request=request)
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Your role ({user.role}) can't do this")
        return user

    return dep


def accessible_document(db: Session, user: User, document_id: int, request: Request | None = None) -> Document:
    """Return the document if this user may open it. Otherwise 404 (not 403) so the
    existence of other people's documents isn't revealed; the denial is audited."""
    doc = db.get(Document, document_id)
    if doc:
        if doc.owner_id == user.id:
            return doc
        if user.role == "admin":
            audit.record(db, "admin_access", user.id, doc.id, {"owner_id": doc.owner_id}, request)
            return doc
        if user.role in SHAREABLE_TO:
            grant = db.scalar(select(DocumentAccess).where(DocumentAccess.document_id == document_id, DocumentAccess.user_id == user.id))
            if grant:
                return doc
        audit.record(db, "access_denied", user.id, doc.id, request=request)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
