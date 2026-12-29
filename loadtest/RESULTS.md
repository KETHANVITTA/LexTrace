# Load test results

Measured with `loadtest/load_test.py` and `loadtest/seed.py`.

**Environment (a floor, not a target):** 1 vCPU. The 4 uvicorn workers, PostgreSQL 16 and the load generator all shared that single core.
Tables created by `alembic upgrade head`. `LLM_BACKEND=fake`, so these numbers measure this service (upload, extraction, chunking,
retrieval, validation, database) and **exclude LLM latency**, which dominates real answers. Embeddings were the dev hashing embedder.

## Concurrent uploads: 100 uploads, 50 at a time, 10 users

| | Errors | p50 | p95 | Wall time |
|---|---|---|---|---|
| Before the fix | 1 HTTP 500 | 1.2 s | 31.2 s | 31.3 s |
| After the fix | 0 | 1.7 s | 3.4 s | 4.0 s |

The load test found a real bug: the upload endpoint was `async def` doing blocking database work, which stalled the event loop and exhausted the
connection pool (`QueuePool limit ... reached`). Making it a plain `def` fixed it; `test_no_endpoint_runs_blocking_work_on_the_event_loop` guards it.

## Question answering with 10,200 documents (30,199 chunks) in the database

| Clients | Requests | Errors | Throughput | p50 | p95 | p99 |
|---|---|---|---|---|---|---|
| 1 at a time | 300 | 0 | 59 req/s | 16 ms | 25 ms | 39 ms |
| 50 concurrent | 500 | 0 | 46 req/s | 883 ms | 1,964 ms | 2,196 ms |

Reading these: with one client the service answers in about 16 ms (excluding the LLM). At 50 concurrent clients the p50 of 0.9 s is queueing, because
throughput was capped by one shared CPU. Latency is independent of corpus size because search is scoped to one document and indexed by `document_id`.
On real hardware with more cores the concurrent figures should be much better; measure on yours.

## Not measured
- Latency with a real LLM or real semantic embeddings (sentence-transformers is far more CPU-heavy than the hashing embedder).
- Pinecone or a Celery worker under load.
- More than one machine.
- Concurrent OCR of large scans.

## Reproduce
```bash
# server (high limits so the limiter doesn't dominate)
cd backend && alembic upgrade head
AUTH_RATE_LIMIT_PER_HOUR=100000 RATE_LIMIT_PER_HOUR=1000000 LLM_BACKEND=fake AUTO_CREATE_TABLES=false uvicorn app.main:app --workers 4
# uploads + queries
python loadtest/load_test.py run --users 10 --uploads 100 --queries 200 --concurrency 50
# scale: seed 10,000 documents, then query them
cd backend && python ../loadtest/seed.py --docs 10000
python loadtest/load_test.py run --existing loadtest@example.com:LoadTest-pass-1 --doc-range <first>-<last> --uploads 0 --queries 500 --concurrency 50
```
