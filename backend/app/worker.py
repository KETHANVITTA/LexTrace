"""Celery worker: `celery -A app.worker.celery_app worker --loglevel=info`"""

from celery import Celery

from .config import get_settings
from .db import SessionLocal
from .services.ingest import ingest_document

_s = get_settings()
celery_app = Celery("clause", broker=_s.redis_url or "memory://", backend=None)
celery_app.conf.update(task_always_eager=_s.celery_eager, task_acks_late=True, worker_prefetch_multiplier=1)


@celery_app.task(name="clause.ingest", autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def ingest(document_id: int) -> None:
    with SessionLocal() as db:
        ingest_document(db, document_id)
