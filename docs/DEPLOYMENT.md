# Deployment

## Local (Docker)
```bash
cp .env.example .env     # set OPENROUTER_API_KEY and JWT_SECRET
docker compose up --build
```
App http://localhost:5173, API docs http://localhost:8000/docs. The backend runs `alembic upgrade head` on start.
Add `--profile async` for a Celery worker (set `INGEST_MODE=celery`), `--profile s3` for MinIO (set `STORAGE_BACKEND=s3`).

## Production checklist
Set `ENVIRONMENT=production`. The API then **refuses to start** unless all of these hold:

| Setting | Requirement |
|---|---|
| `JWT_SECRET` | random, at least 32 characters |
| `OPENROUTER_API_KEY` (or `_FILE`) | set; `LLM_BACKEND` is not `fake` |
| `CORS_ORIGINS` | explicit origins, no `*` |
| `FORCE_HTTPS` | `true` (redirects HTTP and sends HSTS) |
| `EMBEDDING_BACKEND` | not `hashing` (install `sentence-transformers`) |
| `S3_BUCKET` | set when `STORAGE_BACKEND=s3` |

Also:

1. **TLS.** Terminate at a load balancer or ingress. Have it set `X-Forwarded-Proto`, and set `FORWARDED_ALLOW_IPS` to its address so uvicorn trusts the header.
2. **Database.** PostgreSQL 15+. Migrations: `alembic upgrade head`. Keep `workers x (DB_POOL_SIZE + DB_MAX_OVERFLOW)` under `max_connections`.
3. **Redis.** Set `REDIS_URL` when running more than one API worker, otherwise each worker counts rate limits separately.
4. **Storage.** Use S3 with `S3_SSE=AES256` or `aws:kms`. Local disk needs an encrypted volume. MinIO needs a KMS for encryption; the compose dev key is not for production.
5. **Secrets.** Don't bake them into images. Use `OPENROUTER_API_KEY_FILE` so a rotated secret is picked up without a restart, and `OPENROUTER_API_KEY_FALLBACKS` for overlap during rotation.
6. **Frontend.** `frontend/Dockerfile.prod` builds static files behind nginx and proxies `/api`. Treat `nginx.conf` as a starting point.
7. **Retention.** Schedule `python -m app.maintenance purge-audit` daily (default keeps 365 days).
8. **Monitoring.** Logs are JSON on stdout. Alert on `injection_alert`, `low_confidence_answer`, `llm_error` and `rate_limited`. The admin dashboard shows trends.
9. **Backups.** Back up PostgreSQL and the document bucket together; uploaded files and database rows reference each other.
10. **Tune before trusting.** Run `python -m eval.run` against your own labelled questions and set `MIN_RELEVANCE` from the threshold table.

## Scaling notes
- Retrieval is scoped to one document and indexed, so query latency doesn't grow with the number of documents (see `loadtest/RESULTS.md`).
- Throughput is CPU-bound in the API workers: add workers/replicas. LLM latency dominates real answers.
- Use `INGEST_MODE=celery` so large uploads and OCR don't occupy API workers.
- For cross-document search or very large chunk counts, use `VECTOR_BACKEND=pinecone` (index dimension must match the embedder, 384 for MiniLM).

## Not verified here
Docker image builds, MinIO, a real Celery/Redis broker, live Pinecone, the live OpenRouter API, and sentence-transformers embeddings were not exercised in the
environment this was built in. Test each in staging first.
