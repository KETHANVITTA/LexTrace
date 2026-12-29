# Architecture

Clause answers questions about contracts and refuses to answer when the document doesn't support one. Every answer is
checked against the text it came from before the person sees it.

```
 React UI ──HTTPS──▶ nginx ──/api──▶ FastAPI (sync endpoints, thread pool)
                                       │
          ┌────────────────────────────┼─────────────────────────────┐
          ▼                            ▼                             ▼
   PostgreSQL                  File storage                    Redis (optional)
   users, documents, chunks,   local disk or S3/MinIO          rate limits, Celery broker
   queries, audit, feedback    (server-side encryption)
          ▲                            ▲
          └────── Celery worker (optional, INGEST_MODE=celery) ── extraction, OCR, chunking, indexing
                                       │
                          OpenRouter (LLM)    Pinecone (optional vectors)
```

## Answering a question (`POST /api/documents/{id}/ask`)

1. **Authorise.** `accessible_document` returns the document only if the caller owns it, was granted access, or is admin (audited).
   Anything else is a 404, so the existence of other people's documents isn't revealed.
2. **Screen** (`services/safety.py`). Sanitise the text, match injection rules, run token heuristics. A match is blocked with a 400, audited,
   and 5+ per hour per user raises one alert.
3. **Retrieve** (`services/retrieval.py`). Semantic cosine + BM25 + IDF-weighted term coverage, fused by rank; optional cross-encoder rerank.
   If the best relevance is below `MIN_RELEVANCE` the answer is "nothing relevant found" and **the LLM is not called**.
4. **Generate** (`services/rag.py`, `services/llm.py`). Rules and data are in separate XML sections; document text has `<` and `>` escaped.
   OpenRouter is called over plain HTTP with key rotation; token usage and cost are recorded.
5. **Validate** (`services/validation.py`). Citations must exist, quotes must appear verbatim, every figure must appear in the context,
   each sentence must be supported by what it cites. Confidence below 0.75 is flagged with the specific problems.
6. **Present** (`presenters.py`). Citations carry page and section and the exact passage. Viewers get amounts, personal data and
   counterparty names redacted.

## Other flows

| Flow | Where | Notes |
|---|---|---|
| Ingestion | `services/ingest.py`, `services/extract.py`, `services/chunking.py` | PDF text (pdfplumber), per-page OCR fallback (Tesseract), DOCX paragraphs and tables. ~500-token chunks, ~100 overlap, page and section kept. Runs inline, or in Celery. |
| Comparison | `services/clauses.py`, `services/compare.py` | Split into clauses, match one-to-one by wording and title similarity, word-level diff, numeric changes extracted. The optional LLM narrative only sees the list of detected changes, and is discarded if it introduces a number not in that list. |
| Summary | `services/summary.py`, `services/risk.py` | LLM writes the summary and proposes obligations and risks with quotes; each quote is verified against the document. Deterministic risk rules always run. Long documents are summarised in parts. |
| Audit | `services/audit.py` | Row in `audit_log` plus a JSON log line. Never stores raw question text or secrets. `python -m app.maintenance purge-audit` enforces retention. |

## Decisions worth knowing

- **Endpoints are plain `def`, never `async def`.** They do blocking database and extraction work. An `async` upload endpoint stalled the event
  loop and exhausted the connection pool under 50 concurrent uploads; a test now guards against it.
- **Refusal is a feature.** A rejected retrieval costs no LLM call and can't hallucinate.
- **The validator is lexical on purpose.** It's deterministic, free and explainable. It cannot detect a paraphrase that flips meaning
  ("may" vs "must"); `eval/` includes such cases and reports them as misses.
- **Document-scoped conversations.** Search runs inside one document (indexed by `document_id`), so latency doesn't grow with corpus size.
- **First account is admin**; everyone after starts as `client` and sees only their own documents until an admin changes their role.

## Data model

`users`, `documents` (status processing/ready/failed), `document_chunks` (text, page, section, embedding), `document_access`, `conversations`,
`queries` (response, status, confidence, relevance, verification details, tokens, cost), `query_sources`, `answer_feedback`,
`document_summaries`, `audit_log`. Migrations live in `backend/migrations`.
