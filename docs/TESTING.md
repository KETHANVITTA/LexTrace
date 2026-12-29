# Testing

| Layer | Count | Command | What it covers |
|---|---|---|---|
| Backend | 203 | `cd backend && python -m pytest` | Chunking, retrieval, validation, injection rules, redaction, RBAC, audit, rate limits (memory and Redis), comparison, summaries, feedback, dashboard, storage (local and S3), OCR, Celery, Pinecone path, LLM client, production checks, migrations |
| Backend on PostgreSQL | same 203 | `TEST_DB=postgres python -m pytest` | Starts an embedded PostgreSQL 16 (`pgserver`) |
| Frontend | 28 | `cd frontend && npm test` | Citations, low-confidence warning, feedback, chat states, summary, comparison highlighting, dashboard |
| API contract | 10 | `CONTRACT_API_URL=http://localhost:8002 npm test` | The UI's real API client against a live backend; see the header of `src/test/contract.test.ts` |
| End to end | 11 | `cd e2e && npm install && npx playwright install chromium && npx playwright test` | Browser flows against the real backend with a fake LLM. **Written but never run in the build environment** |
| Retrieval/validation evaluation | 23+10 questions, 22 answers | `cd backend && python -m eval.run` | Also asserted in `test_dashboard_and_ops.py` as a regression floor |
| Load | n/a | `python loadtest/load_test.py run ...` | See `loadtest/RESULTS.md` |
| Lint | n/a | `ruff check . && ruff format --check .`, `npm run lint` | |

Total automated tests: 203 backend + 38 frontend + 11 E2E = 252 (E2E counted but unrun).

## Notes
- Tests use `LLM_BACKEND=fake`. The fake returns a quote of the first source, or a fabricated claim if the question contains `HALLUCINATE`.
  Real model behaviour is not covered.
- The relevance gate is sensitive to wording. Test questions must overlap the contract's vocabulary (a fixed E2E test was caught by the contract test).
- The tests broke the code on purpose during development (disabling the number check, redaction, and injection screen each made tests fail).
- `eval/data.py` is synthetic and hand-labelled. It is a regression check, not a benchmark. Add your own contracts and questions before relying on its numbers.
