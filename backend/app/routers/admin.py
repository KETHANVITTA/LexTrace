from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require
from ..models import AnswerFeedback, AuditLog, Document, Query, User
from ..permissions import ROLES
from ..schemas import RoleIn
from ..services import audit
from ..services.text_utils import tokens

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users")
def list_users(db: Session = Depends(get_db), _: User = Depends(require("admin"))):
    return [{"id": u.id, "email": u.email, "role": u.role, "last_login": u.last_login} for u in db.scalars(select(User).order_by(User.id))]


@router.patch("/users/{user_id}")
def set_role(user_id: int, body: RoleIn, request: Request, db: Session = Depends(get_db), admin: User = Depends(require("admin"))):
    if body.role not in ROLES:
        raise HTTPException(422, f"Role must be one of: {', '.join(ROLES)}")
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if target.id == admin.id and body.role != "admin":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't remove your own admin role")
    old, target.role = target.role, body.role
    db.commit()
    audit.record(db, "role_changed", admin.id, details={"target_id": target.id, "from": old, "to": body.role}, request=request)
    return {"id": target.id, "email": target.email, "role": target.role}


@router.get("/audit")
def audit_log(
    action: str | None = None,
    user_id: int | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    _: User = Depends(require("admin")),
):
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 500))
    if action:
        q = q.where(AuditLog.action == action)
    if user_id:
        q = q.where(AuditLog.user_id == user_id)
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "action": r.action,
            "document_id": r.document_id,
            "details": r.details,
            "ip_address": r.ip_address,
            "created_at": r.created_at,
        }
        for r in db.scalars(q)
    ]


@router.get("/metrics")
def metrics(hours: int = 24, db: Session = Depends(get_db), _: User = Depends(require("admin"))):
    since = datetime.now(UTC) - timedelta(hours=hours)
    count = lambda stmt: db.scalar(stmt) or 0  # noqa: E731
    queries = count(select(func.count()).select_from(Query).where(Query.created_at >= since))
    by_status = dict(db.execute(select(Query.status, func.count()).where(Query.created_at >= since).group_by(Query.status)).all())
    actions = dict(db.execute(select(AuditLog.action, func.count()).where(AuditLog.created_at >= since).group_by(AuditLog.action)).all())
    answered = queries - by_status.get("no_relevant_context", 0)
    return {
        "window_hours": hours,
        "documents_total": count(select(func.count()).select_from(Document)),
        "documents_uploaded": actions.get("doc_upload", 0),
        "questions": queries,
        "by_status": by_status,
        "low_confidence_rate": round(by_status.get("low_confidence", 0) / answered, 3) if answered else None,
        "avg_latency_ms": db.scalar(select(func.avg(Query.latency_ms)).where(Query.created_at >= since)),
        "avg_confidence": db.scalar(select(func.avg(Query.confidence_score)).where(Query.created_at >= since)),
        "active_users": count(
            select(func.count(func.distinct(AuditLog.user_id))).where(AuditLog.created_at >= since, AuditLog.user_id.is_not(None))
        ),
        "injection_blocked": actions.get("injection_blocked", 0),
        "access_denied": actions.get("access_denied", 0) + actions.get("permission_denied", 0),
    }


def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return round(v[min(len(v) - 1, int(round(p * (len(v) - 1))))], 1)


@router.get("/dashboard")
def dashboard(days: int = 7, db: Session = Depends(get_db), _: User = Depends(require("admin"))):
    """Daily activity, quality, latency, usage and engagement for the monitoring page."""
    days = min(max(days, 1), 90)
    today = datetime.now(UTC).date()
    since = datetime.combine(today - timedelta(days=days - 1), datetime.min.time(), tzinfo=UTC)
    queries = db.execute(
        select(
            Query.created_at,
            Query.status,
            Query.latency_ms,
            Query.confidence_score,
            Query.retrieval_quality,
            Query.prompt_tokens,
            Query.completion_tokens,
            Query.cost_usd,
        ).where(Query.created_at >= since)
    ).all()
    events = db.execute(select(AuditLog.created_at, AuditLog.action, AuditLog.user_id).where(AuditLog.created_at >= since)).all()
    ratings = db.execute(
        select(AnswerFeedback.rating, func.count()).where(AnswerFeedback.created_at >= since).group_by(AnswerFeedback.rating)
    ).all()

    day = lambda dt: (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).date().isoformat()  # noqa: E731
    series = {
        (today - timedelta(days=i)).isoformat(): {
            "questions": 0,
            "low_confidence": 0,
            "no_relevant_context": 0,
            "uploads": 0,
            "injection_blocked": 0,
            "active_users": set(),
        }
        for i in range(days - 1, -1, -1)
    }
    for q in queries:
        d = series.get(day(q.created_at))
        if d:
            d["questions"] += 1
            if q.status in ("low_confidence", "no_relevant_context"):
                d[q.status] += 1
    for e in events:
        d = series.get(day(e.created_at))
        if not d:
            continue
        if e.user_id is not None:
            d["active_users"].add(e.user_id)
        if e.action == "doc_upload":
            d["uploads"] += 1
        elif e.action == "injection_blocked":
            d["injection_blocked"] += 1
    daily = [{"date": k, **{kk: (len(vv) if kk == "active_users" else vv) for kk, vv in v.items()}} for k, v in series.items()]

    lat = [q.latency_ms for q in queries if q.latency_ms is not None]
    conf = [q.confidence_score for q in queries if q.confidence_score is not None]
    by_status: dict[str, int] = {}
    for q in queries:
        by_status[q.status] = by_status.get(q.status, 0) + 1
    answered = len(queries) - by_status.get("no_relevant_context", 0)
    rated = dict(ratings)
    rated_total = sum(rated.values())
    return {
        "days": days,
        "totals": {
            "questions": len(queries),
            "by_status": by_status,
            "low_confidence_rate": round(by_status.get("low_confidence", 0) / answered, 3) if answered else None,
            "no_context_rate": round(by_status.get("no_relevant_context", 0) / len(queries), 3) if queries else None,
            "uploads": sum(d["uploads"] for d in daily),
            "injection_blocked": sum(d["injection_blocked"] for d in daily),
            "active_users": len({e.user_id for e in events if e.user_id is not None}),
            "avg_confidence": round(sum(conf) / len(conf), 3) if conf else None,
        },
        "latency_ms": {"p50": _pct(lat, 0.5), "p95": _pct(lat, 0.95), "max": max(lat) if lat else None},
        "usage": {
            "prompt_tokens": sum(q.prompt_tokens or 0 for q in queries),
            "completion_tokens": sum(q.completion_tokens or 0 for q in queries),
            "cost_usd": round(sum(q.cost_usd for q in queries if q.cost_usd is not None), 4)
            if any(q.cost_usd is not None for q in queries)
            else None,
        },
        "feedback": {
            "counts": rated,
            "total": rated_total,
            "helpful_rate": round((rated.get("helpful", 0) + 0.5 * rated.get("partially_helpful", 0)) / rated_total, 3)
            if rated_total
            else None,
        },
        "daily": daily,
    }


@router.get("/feedback")
def feedback_patterns(limit: int = 20, db: Session = Depends(get_db), _: User = Depends(require("admin"))):
    """Where does the assistant struggle? Ratings by answer type, retrieval quality, and the words common to unhelpful questions."""
    rows = db.execute(
        select(AnswerFeedback, Query).join(Query, Query.id == AnswerFeedback.query_id).order_by(AnswerFeedback.id.desc())
    ).all()
    by_status: dict[str, dict[str, int]] = {}
    by_relevance: dict[str, dict[str, int]] = {}
    bad_terms: dict[str, int] = {}
    unhelpful = []
    for fb, q in rows:
        by_status.setdefault(q.status, {}).setdefault(fb.rating, 0)
        by_status[q.status][fb.rating] += 1
        r = q.retrieval_quality
        bucket = "unknown" if r is None else "<0.35" if r < 0.35 else "0.35-0.6" if r < 0.6 else ">=0.6"
        by_relevance.setdefault(bucket, {}).setdefault(fb.rating, 0)
        by_relevance[bucket][fb.rating] += 1
        if fb.rating == "not_helpful":
            for t in set(tokens(q.user_query)):
                bad_terms[t] = bad_terms.get(t, 0) + 1
            if len(unhelpful) < limit:
                unhelpful.append(
                    {
                        "query_id": q.id,
                        "document_id": q.conversation.document_id,
                        "question": q.user_query,
                        "status": q.status,
                        "confidence": q.confidence_score,
                        "relevance": q.retrieval_quality,
                        "comment": fb.comment,
                    }
                )
    top = sorted(((t, n) for t, n in bad_terms.items() if n > 1), key=lambda x: -x[1])[:10]
    return {
        "total": len(rows),
        "by_answer_status": by_status,
        "by_retrieval_relevance": by_relevance,
        "recurring_terms_in_unhelpful_questions": [{"term": t, "count": n} for t, n in top],
        "recent_unhelpful": unhelpful,
    }
