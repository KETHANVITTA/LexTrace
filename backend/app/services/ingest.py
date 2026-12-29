"""Turn an uploaded file into chunks and vectors. Used inline (sync) or by the Celery worker."""

from sqlalchemy.orm import Session

from ..logging_config import get_logger
from ..models import Document, DocumentChunk
from . import storage, vectorstore
from .chunking import chunk_blocks
from .extract import Block, ExtractionError, extract

log = get_logger("ingest")


def load_blocks(doc: Document) -> tuple[list[Block], int]:
    with storage.get_storage().local_copy(doc.file_path) as path:
        return extract(path, doc.file_type)


def ingest_document(db: Session, document_id: int) -> Document:
    """Extract, chunk and index a document. Sets status to ready, or failed with a user-readable error."""
    doc = db.get(Document, document_id)
    if doc is None:
        raise LookupError(f"document {document_id} not found")
    try:
        blocks, page_count = load_blocks(doc)
        chunks = chunk_blocks(blocks)
        rows = [
            DocumentChunk(
                document_id=doc.id,
                chunk_index=c.index,
                chunk_text=c.text,
                page_number=c.page,
                section_header=c.section,
                token_count=c.tokens,
            )
            for c in chunks
        ]
        db.add_all(rows)
        db.flush()  # ids are needed by external vector stores
        vectorstore.index_chunks(doc.id, rows)
        doc.page_count = page_count
        doc.status, doc.error = "ready", None
        db.commit()
        log.info("ingested", document_id=doc.id, chunks=len(rows), pages=page_count)
    except ExtractionError as exc:
        db.rollback()
        doc = db.get(Document, document_id)
        doc.status, doc.error = "failed", str(exc)[:500]
        db.commit()
        log.warning("ingest_failed", document_id=doc.id, error=str(exc)[:200])
    return doc
