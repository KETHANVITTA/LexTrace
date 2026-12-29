from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # "production" enables startup safety checks, HTTPS redirect and HSTS
    force_https: bool = False
    auto_create_tables: bool = True  # dev convenience; production runs `alembic upgrade head` instead
    database_url: str = "sqlite:///./dev.db"
    # Keep api_workers x (db_pool_size + db_max_overflow) below PostgreSQL's max_connections (100 by default).
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    max_upload_mb: int = 50

    # File storage: "local" or "s3" (AWS S3 / MinIO). S3 objects are written with server-side encryption.
    storage_backend: str = "local"
    storage_dir: str = "./storage"
    s3_bucket: str = ""
    s3_endpoint_url: str = ""  # set for MinIO, e.g. http://minio:9000
    s3_region: str = "us-east-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_sse: str = "AES256"  # server-side encryption: "AES256", "aws:kms" or "none" (MinIO without a KMS rejects encryption)

    # Ingestion: "sync" processes inside the upload request; "celery" hands it to a worker (needs Redis).
    ingest_mode: str = "sync"
    redis_url: str = ""
    celery_eager: bool = False  # run tasks inline (tests / single-process dev)

    jwt_secret: str = "change-me-in-production"
    jwt_expire_minutes: int = 60

    # LLM via OpenRouter (OpenAI-compatible). LLM_BACKEND=fake for offline dev/tests.
    llm_backend: str = "openrouter"
    openrouter_api_key: str = ""
    openrouter_api_key_fallbacks: str = ""  # comma-separated; tried in order if the primary is rejected (key rotation)
    openrouter_api_key_file: str = ""  # optional file read on every call, so a rotated secret needs no restart
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "anthropic/claude-sonnet-4.5"  # check openrouter.ai/models for current slugs
    llm_max_tokens: int = 1000
    llm_cost_per_1m_input: float = 0.0  # USD; leave 0 to rely on provider-reported cost only
    llm_cost_per_1m_output: float = 0.0

    # Embeddings: "hashing" (dev only, lexical) or "sentence-transformers"
    embedding_backend: str = "hashing"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384

    # Vector search: "local" (embeddings in the DB, brute-force cosine) or "pinecone"
    vector_backend: str = "local"
    pinecone_api_key: str = ""
    pinecone_index: str = ""

    ocr_enabled: bool = True  # scanned PDF pages are read with Tesseract
    ocr_language: str = "eng"
    ocr_max_pages: int = 200

    top_k: int = 5
    max_query_chars: int = 500

    # Retrieval evaluation. Relevance is 0-1: max(semantic cosine, IDF-weighted query-term coverage),
    # or the cross-encoder score when RERANKER_BACKEND=cross-encoder (use ~0.6 there).
    min_relevance: float = 0.35
    low_confidence_threshold: float = 0.75
    reranker_backend: str = "none"  # "none" | "cross-encoder"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # Safety / limits
    rate_limit_per_hour: int = 100  # per authenticated user
    auth_rate_limit_per_hour: int = 20  # per IP on login/register
    injection_alert_threshold: int = 5  # blocked attempts per user per hour
    audit_retention_days: int = 365
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def check_production(s: Settings) -> list[str]:
    """Problems that must stop a production start. Empty list = fine."""
    if s.environment != "production":
        return []
    problems = []
    if s.jwt_secret in ("", "change-me-in-production") or len(s.jwt_secret) < 32:
        problems.append("JWT_SECRET must be a random string of at least 32 characters")
    if s.llm_backend == "fake":
        problems.append("LLM_BACKEND=fake is not allowed in production")
    if s.llm_backend != "fake" and not (s.openrouter_api_key or s.openrouter_api_key_file):
        problems.append("OPENROUTER_API_KEY (or OPENROUTER_API_KEY_FILE) is required")
    if "*" in s.cors_origins:
        problems.append("CORS_ORIGINS must list explicit origins, not *")
    if not s.force_https:
        problems.append("FORCE_HTTPS=true is required in production")
    if s.storage_backend == "s3" and not s.s3_bucket:
        problems.append("S3_BUCKET is required when STORAGE_BACKEND=s3")
    if s.embedding_backend == "hashing":
        problems.append("EMBEDDING_BACKEND=hashing is a dev-only lexical embedder; use sentence-transformers")
    return problems
