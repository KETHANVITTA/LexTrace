# Clause: legal document intelligence

Upload a PDF or DOCX contract, ask questions, and get answers with page-referenced sources that are **checked against the document**. Also: clause-level
comparison of two versions, summaries with verified obligations and risk flags, role-based access, an audit trail, and an admin dashboard.

All four phases of the roadmap are in this one codebase. See `docs/` for details.

## Quick start
```bash
cp .env.example .env        # add OPENROUTER_API_KEY and a JWT_SECRET
docker compose up --build   # app at http://localhost:5173, API docs at http://localhost:8000/docs
```
The first account you register becomes the administrator. No key yet? Set `LLM_BACKEND=fake` to try everything except real answers.

Without Docker:
```bash
cd backend && pip install -r requirements-dev.txt          # also install tesseract-ocr for scanned PDFs
LLM_BACKEND=fake uvicorn app.main:app --reload
cd frontend && npm install && npm run dev
```

## What's in it
| Area | Features |
|---|---|
| Documents | PDF/DOCX upload, OCR for scans, validation, S3/MinIO or local storage, optional background ingestion (Celery) |
| Answers | Hybrid retrieval, relevance gate, citations with page and section, post-generation validation, confidence and warnings |
| Analysis | Contract comparison, summary, obligations, risk rules, answer feedback |
| Safety | Injection screening and alerts, role-based redaction, audit log, rate limits, production start-up checks, key rotation |
| Ops | Admin dashboard, structured logs, usage and cost tracking, Alembic migrations, CI, load-test tools, evaluation harness |

## Tests
```bash
cd backend && python -m pytest                      # 203 tests
cd backend && TEST_DB=postgres python -m pytest     # same suite on a real PostgreSQL
cd backend && python -m eval.run                    # retrieval + validation evaluation
cd frontend && npm test                             # 38 tests (10 need CONTRACT_API_URL; see docs/TESTING.md)
cd e2e && npm install && npx playwright install chromium && npx playwright test   # 11 browser tests
```

## Honest status
- **Verified:** backend suite on SQLite and PostgreSQL 16, lint, migrations, frontend tests, the UI's API client against a live backend, OCR with real Tesseract,
  S3 with encryption (moto), Redis limiter (fakeredis), load test on PostgreSQL.
- **Written but not run:** the Playwright E2E tests, Docker image builds, the CI workflow, MinIO, a real Celery/Redis broker, live Pinecone, the live OpenRouter API,
  sentence-transformers embeddings and the cross-encoder.
- **Default embeddings are a dev-only lexical hashing embedder.** Install `sentence-transformers` and set `EMBEDDING_BACKEND=sentence-transformers`
  for real semantic search. Production start-up refuses the hashing embedder.
- **The validator is a lexical check.** It catches invented figures, quotes and citations but not paraphrases that flip meaning.
- `MIN_RELEVANCE` (0.35) is tuned on a small synthetic set. Tune it on your own contracts with `python -m eval.run`.
- Not legal advice; no compliance certification.

## Layout
```
backend/    FastAPI app, migrations, tests, evaluation harness
frontend/   React + TypeScript UI, component and contract tests
e2e/        Playwright browser tests
loadtest/   Load test and seeding tools, measured results
docs/       Architecture, API, user guide, deployment, security, testing, resume notes
```
