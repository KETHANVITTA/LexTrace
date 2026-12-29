# Resume notes: what you can claim, and what you can't

Everything below is something this repository demonstrates or measured. Don't use numbers that aren't here. The original prompt's
"95%+ accuracy", "zero hallucinations in production", "85% fewer false positives" and "deployed" were never measured or true of this project.

## Bullets you can defend (edit to match what you actually did)

- Built a retrieval-augmented Q&A platform for contracts (FastAPI, PostgreSQL, React/TypeScript, OpenRouter) with hybrid retrieval (semantic + BM25 +
  term coverage), a relevance gate that refuses to call the LLM when nothing relevant is found, and citations with page, section and exact passage.
- Added a post-generation validator that checks every citation, quoted passage and figure against the retrieved text. On a 22-case labelled set it
  flagged 10 of 13 unsupported answers with no false alarms; the 3 misses were meaning-flipping paraphrases, which I documented as a known limitation.
- Implemented role-based access (5 roles, document-level grants, role-based redaction), prompt-injection screening with alerting, a full audit trail,
  per-user rate limiting (in-process and Redis), and production start-up checks.
- Built clause-level contract comparison with word-level highlighting and extraction of changed numbers, plus summarisation whose obligation
  quotes are verified against the source document.
- Load-tested against PostgreSQL: found and fixed an event-loop-blocking upload endpoint (100 concurrent uploads: 31 s p95 with a 500 error, down to 3.4 s
  with none). Per-question service latency with 10,000+ documents was a p95 of 25 ms excluding the LLM (single client, 1 vCPU).
- 250+ automated tests (203 backend on SQLite and PostgreSQL, 38 frontend including a live API-contract test, 11 Playwright specs), CI workflow,
  Alembic migrations, Docker Compose.

## Say carefully
- "Hallucination detection" is a lexical grounding check, not proof of faithfulness.
- The evaluation sets are small and synthetic. Say "on a small labelled set", not "95% accurate".
- HIPAA/SOC 2: the controls help; nothing was certified or audited.
- The Playwright suite has not been run, and Docker images, MinIO, a real Celery broker, Pinecone and the live LLM were not exercised during the build.
  Run them and fix what breaks before claiming them.
- The latency figure excludes the LLM and used a fake model.
