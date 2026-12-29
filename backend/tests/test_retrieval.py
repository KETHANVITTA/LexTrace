import pytest

from app.config import get_settings
from app.db import SessionLocal
from app.models import Document, DocumentChunk, User
from app.services import retrieval, vectorstore

TEXTS = [
    "1. Payment Terms. The Client shall pay all undisputed invoices within thirty (30) days of receipt. Late payments accrue interest.",
    "2. Termination. Either party may terminate this Agreement for convenience upon sixty (60) days written notice.",
    "3. Limitation of Liability. Neither party's aggregate liability shall exceed the fees paid in the preceding twelve months.",
    "4. Confidentiality. Each party shall keep Confidential Information secret for five years after disclosure.",
]


@pytest.fixture
def doc_id():
    with SessionLocal() as db:
        u = User(email="x@example.com", password_hash="x")
        db.add(u)
        db.flush()
        d = Document(name="t.pdf", file_path="x", file_type="pdf", owner_id=u.id)
        d.chunks = [DocumentChunk(chunk_index=i, chunk_text=t, token_count=40, page_number=i + 1) for i, t in enumerate(TEXTS)]
        db.add(d)
        db.flush()
        vectorstore.index_chunks(d.id, d.chunks)
        db.commit()
        return d.id


def search(doc_id, q):
    with SessionLocal() as db:
        r = retrieval.search(db, doc_id, q)
        return r, [h.chunk.chunk_index for h in r.hits]


@pytest.mark.parametrize(
    "q,expected",
    [
        ("How much notice is required to terminate?", 1),
        ("What is the cap on liability?", 2),
        ("When are invoices paid and what interest applies to late payments?", 0),
        ("How long does confidentiality last?", 3),
    ],
)
def test_relevant_chunk_ranks_first_and_is_accepted(doc_id, q, expected):
    r, idx = search(doc_id, q)
    assert idx[0] == expected
    assert r.accepted and r.best >= get_settings().min_relevance


@pytest.mark.parametrize("q", ["What is the capital of France?", "Who won the world cup final?", "recipe for chocolate cake"])
def test_irrelevant_question_is_rejected(doc_id, q):
    r, _ = search(doc_id, q)
    assert not r.accepted


def test_threshold_is_configurable(doc_id, monkeypatch):
    monkeypatch.setattr(get_settings(), "min_relevance", 0.99)
    r, _ = search(doc_id, "How much notice is required to terminate?")
    assert not r.accepted


def test_empty_or_stopword_only_query(doc_id):
    r, _ = search(doc_id, "what is the?")
    assert r.hits == [] and not r.accepted


def test_returns_at_most_top_k(doc_id):
    r, _ = search(doc_id, "party shall")
    assert len(r.hits) <= get_settings().top_k
