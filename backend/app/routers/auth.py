from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..models import User
from ..presenters import user_out
from ..schemas import Credentials, TokenOut, UserOut
from ..security import create_token, hash_password, verify_password
from ..services import audit, ratelimit

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _limit_by_ip(request: Request) -> None:
    ok, retry = ratelimit.hit(f"auth:{audit.client_ip(request)}", get_settings().auth_rate_limit_per_hour)
    if not ok:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many sign-in attempts. Try again later.", headers={"Retry-After": str(retry)}
        )


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: Credentials, request: Request, db: Session = Depends(get_db)):
    _limit_by_ip(request)
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    # The first account bootstraps the system as admin. Everyone after that starts as a client
    # (sees only their own documents); an admin promotes people via PATCH /api/admin/users/{id}.
    first = (db.scalar(select(func.count()).select_from(User)) or 0) == 0
    user = User(email=email, password_hash=hash_password(body.password), role="admin" if first else "client")
    db.add(user)
    db.commit()
    audit.record(db, "register", user.id, details={"role": user.role}, request=request)
    return TokenOut(access_token=create_token(user.id))


@router.post("/login", response_model=TokenOut)
def login(body: Credentials, request: Request, db: Session = Depends(get_db)):
    _limit_by_ip(request)
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        audit.record(db, "login_failed", user.id if user else None, details={"known_account": bool(user)}, request=request)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect")
    user.last_login = datetime.now(UTC)
    db.commit()
    audit.record(db, "login", user.id, request=request)
    return TokenOut(access_token=create_token(user.id))


@router.post("/refresh", response_model=TokenOut)
def refresh(user: User = Depends(current_user)):
    """Exchange a still-valid token for a fresh one."""
    return TokenOut(access_token=create_token(user.id))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user_out(user)
