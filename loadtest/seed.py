"""Bulk-insert synthetic documents straight into the database, to test search at scale.

    cd backend && DATABASE_URL=postgresql+psycopg://... python ../loadtest/seed.py --docs 10000

Creates a lawyer account (loadtest@example.com / LoadTest-pass-1) that owns the documents, each with a few
chunks and embeddings, and prints the id range for `load_test.py run --existing ... --doc-range ...`.
"""
import argparse
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from sqlalchemy import select  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import Document, DocumentChunk, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services.embeddings import get_embedder  # noqa: E402

TOPICS = {
    "Payment Terms": "The Client shall pay all undisputed invoices within {n} days of receipt. Late payments accrue interest at 1.5% per month.",
    "Termination": "Either party may terminate this Agreement upon {n} days written notice. Material breach not cured within fifteen days permits immediate termination.",
    "Confidentiality": "Each party shall keep Confidential Information secret for {n} years after termination and use it only for this Agreement.",
    "Limitation of Liability": "Neither party's aggregate liability shall exceed the fees paid in the preceding {n} months. Indirect damages are excluded.",
    "Governing Law": "This Agreement is governed by the laws of the State of Delaware. Disputes shall be resolved by courts in Wilmington.",
    "Data Protection": "The Supplier shall notify the Client of any data breach within {n} hours and process personal data only on written instructions.",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=10000)
    ap.add_argument("--chunks-per-doc", type=int, default=3)
    ap.add_argument("--batch", type=int, default=250)
    a = ap.parse_args()
    Base.metadata.create_all(engine)
    emb = get_embedder()
    rng = random.Random(7)
    t0 = time.time()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "loadtest@example.com"))
        if not user:
            user = User(email="loadtest@example.com", password_hash=hash_password("LoadTest-pass-1"), role="lawyer")
            db.add(user)
            db.commit()
        first_id = None
        for start in range(0, a.docs, a.batch):
            docs = []
            for i in range(start, min(start + a.batch, a.docs)):
                d = Document(name=f"seed-{i}.docx", file_path="-", file_type="docx", owner_id=user.id, page_count=3, status="ready")
                topics = rng.sample(list(TOPICS), a.chunks_per_doc)
                d.chunks = [
                    DocumentChunk(chunk_index=k, page_number=k + 1, section_header=t, token_count=60,
                                  chunk_text=f"{k + 1}. {t}\n" + TOPICS[t].format(n=rng.choice([10, 15, 30, 45, 60, 90])))
                    for k, t in enumerate(topics)
                ]
                docs.append(d)
            vecs = emb.embed([c.chunk_text for d in docs for c in d.chunks])
            it = iter(vecs)
            for d in docs:
                for c in d.chunks:
                    c.embedding = [round(float(x), 4) for x in next(it)]  # 4 decimals keeps the JSON small
            db.add_all(docs)
            db.commit()
            first_id = first_id or docs[0].id
            print(f"\r{min(start + a.batch, a.docs)}/{a.docs} documents", end="", flush=True)
        total_chunks = db.query(DocumentChunk).count()
    print(f"\nseeded in {time.time() - t0:.0f}s; total chunks in database: {total_chunks}")
    print(f"--existing loadtest@example.com:LoadTest-pass-1 --doc-range {first_id}-{first_id + a.docs - 1}")


if __name__ == "__main__":
    main()
