from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..logging_config import get_logger
from ..models import AuditLog

log = get_logger("audit")


def client_ip(request: Request | None) -> str | None:
    # Behind a proxy, configure uvicorn --proxy-headers so request.client is the real address.
    return request.client.host if request and request.client else None


def record(
    db: Session,
    action: str,
    user_id: int | None = None,
    document_id: int | None = None,
    details: dict | None = None,
    request: Request | None = None,
) -> AuditLog:
    """Write an audit row and a JSON log line. Never put raw query text or secrets in `details`."""
    row = AuditLog(user_id=user_id, action=action, document_id=document_id, details=details or {}, ip_address=client_ip(request))
    db.add(row)
    db.commit()
    log.info("audit", action=action, user_id=user_id, document_id=document_id, **(details or {}))
    return row


def check_injection_alert(db: Session, user_id: int, request: Request | None = None) -> bool:
    """Raise an alert once per hour when a user trips the injection filter too often."""
    s = get_settings()
    since = datetime.now(UTC) - timedelta(hours=1)
    blocked = (
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.user_id == user_id, AuditLog.action == "injection_blocked", AuditLog.created_at >= since)
        )
        or 0
    )
    if blocked < s.injection_alert_threshold:
        return False
    already = (
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.user_id == user_id, AuditLog.action == "injection_alert", AuditLog.created_at >= since)
        )
        or 0
    )
    if already:
        return False
    record(db, "injection_alert", user_id, details={"blocked_last_hour": blocked}, request=request)
    log.critical("injection_alert", user_id=user_id, blocked_last_hour=blocked)
    return True


def purge_expired(db: Session) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=get_settings().audit_retention_days)
    res = db.execute(delete(AuditLog).where(AuditLog.created_at < cutoff))
    db.commit()
    return res.rowcount or 0
