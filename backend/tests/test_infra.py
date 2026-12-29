"""Storage (local + encrypted S3), OCR, async ingestion, Pinecone path, Redis limiter, LLM client, production checks."""

import shutil

import boto3
import fakeredis
import httpx
import numpy as np
import pytest
from moto import mock_aws

from app.config import Settings, check_production, get_settings
from app.db import SessionLocal
from app.models import Document, DocumentChunk
from app.services import llm, ratelimit, storage, vectorstore
from tests.conftest import make_blank_pdf, make_pdf, make_scanned_pdf, signup, upload

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")


@pytest.fixture
def use(monkeypatch):
    def _set(**kw):
        for k, v in kw.items():
            monkeypatch.setattr(get_settings(), k, v)
        storage.get_storage.cache_clear()

    yield _set
    storage.get_storage.cache_clear()


# ---- local storage -------------------------------------------------------------------------


def test_local_storage_roundtrip_and_blocks_traversal(tmp_path):
    s = storage.LocalStorage(str(tmp_path))
    s.put("a.pdf", b"data")
    assert s.get("a.pdf") == b"data" and s.exists("a.pdf")
    with pytest.raises(ValueError):
        s.get("../../etc/passwd")
    s.delete("a.pdf")
    assert not s.exists("a.pdf")
    with s.local_copy("x.pdf") as p:
        assert p.name == "x.pdf"


def test_storage_keys_are_server_generated():
    k1, k2 = storage.new_key("pdf"), storage.new_key("pdf")
    assert k1 != k2 and k1.endswith(".pdf") and "/" not in k1


# ---- S3 with server-side encryption ----------------------------------------------------------


@mock_aws
def test_s3_objects_are_encrypted_at_rest():
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="docs")
    s = storage.S3Storage("docs", access_key="k", secret_key="s")
    s.put("a.pdf", b"secret contract")
    head = s.client.head_object(Bucket="docs", Key="a.pdf")
    assert head["ServerSideEncryption"] == "AES256"
    assert s.get("a.pdf") == b"secret contract" and s.exists("a.pdf") and not s.exists("nope")
    with s.local_copy("a.pdf") as p:
        assert p.read_bytes() == b"secret contract"
    s.delete("a.pdf")
    assert not s.exists("a.pdf")


@mock_aws
def test_s3_encryption_can_be_switched_off_for_minio_without_kms():
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="docs")
    s = storage.S3Storage("docs", access_key="k", secret_key="s", sse="none")
    s.put("a.pdf", b"x")
    assert "ServerSideEncryption" not in s.client.head_object(Bucket="docs", Key="a.pdf")


@mock_aws
def test_api_flow_on_s3_backend(client, auth, use):
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="docs")
    use(storage_backend="s3", s3_bucket="docs", s3_access_key="k", s3_secret_key="s", s3_endpoint_url="", s3_region="us-east-1")
    doc = upload(client, auth, make_pdf()).json()
    assert doc["status"] == "ready"
    assert client.get(f"/api/documents/{doc['id']}/file", headers=auth).content.startswith(b"%PDF")
    assert (
        client.post(
            f"/api/documents/{doc['id']}/ask", headers=auth, json={"question": "How much notice is needed to terminate?"}
        ).status_code
        == 200
    )
    assert client.delete(f"/api/documents/{doc['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/documents/{doc['id']}", headers=auth).status_code == 404


# ---- OCR -------------------------------------------------------------------------------------


@needs_tesseract
def test_scanned_pdf_is_read_with_ocr_and_answerable(client, auth):
    r = upload(client, auth, make_scanned_pdf(), "scan.pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "ready" and doc["page_count"] == 1
    with SessionLocal() as db:
        text = " ".join(c.chunk_text for c in db.query(DocumentChunk).filter_by(document_id=doc["id"])).lower()
    assert "payment" in text and "terminate" in text
    b = client.post(f"/api/documents/{doc['id']}/ask", headers=auth, json={"question": "How much notice to terminate?"}).json()
    assert b["status"] != "no_relevant_context"


def test_scanned_pdf_without_ocr_gets_a_clear_error(client, auth, use):
    use(ocr_enabled=False)
    r = upload(client, auth, make_scanned_pdf(), "scan.pdf")
    assert r.status_code == 422 and "OCR" in r.json()["detail"]


def test_missing_tesseract_engine_is_reported_clearly(client, auth, monkeypatch):
    import pytesseract

    def missing(*a, **k):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(pytesseract, "image_to_string", missing)
    r = upload(client, auth, make_scanned_pdf(), "scan.pdf")
    assert r.status_code == 422 and "Tesseract" in r.json()["detail"]


def test_blank_pdf_is_rejected_not_indexed(client, auth, use):
    use(ocr_enabled=False)
    assert upload(client, auth, make_blank_pdf(), "blank.pdf").status_code == 422
    assert client.get("/api/documents", headers=auth).json() == []


def test_corrupt_pdf_is_a_422(client, auth):
    r = upload(client, auth, b"%PDF-1.4 this is not really a pdf", "bad.pdf")
    assert r.status_code == 422


# ---- async ingestion (Celery) ----------------------------------------------------------------


@pytest.fixture
def celery_mode(use):
    from app.worker import celery_app

    celery_app.conf.task_always_eager = True
    use(ingest_mode="celery")


def test_celery_ingestion_marks_document_ready(client, auth, celery_mode):
    r = upload(client, auth, make_pdf())
    assert r.status_code == 201 and r.json()["status"] == "ready"
    assert client.post(f"/api/documents/{r.json()['id']}/ask", headers=auth, json={"question": "notice to terminate?"}).status_code == 200


def test_celery_failure_is_recorded_on_the_document(client, auth, celery_mode, use):
    use(ocr_enabled=False)
    d = upload(client, auth, make_blank_pdf(), "blank.pdf").json()
    assert d["status"] == "failed" and "No text" in d["error"]
    assert client.post(f"/api/documents/{d['id']}/ask", headers=auth, json={"question": "anything"}).status_code == 409


def test_documents_still_processing_cannot_be_queried(client, auth):
    doc = upload(client, auth, make_pdf()).json()
    with SessionLocal() as db:
        db.get(Document, doc["id"]).status = "processing"
        db.commit()
    r = client.post(f"/api/documents/{doc['id']}/ask", headers=auth, json={"question": "notice to terminate?"})
    assert r.status_code == 409 and "still being processed" in r.json()["detail"]
    assert client.get("/api/documents", headers=auth).json()[0]["status"] == "processing"


# ---- Pinecone path (fake index) --------------------------------------------------------------


class FakeIndex:
    def __init__(self):
        self.ns: dict[str, dict[str, list[float]]] = {}
        self.deleted: list[str] = []

    def upsert(self, vectors, namespace):
        self.ns.setdefault(namespace, {}).update({v["id"]: v["values"] for v in vectors})

    def query(self, vector, top_k, namespace):
        q = np.asarray(vector)
        hits = sorted(((float(q @ np.asarray(v)), i) for i, v in self.ns.get(namespace, {}).items()), reverse=True)[:top_k]
        return {"matches": [{"id": i, "score": s} for s, i in hits]}

    def delete(self, delete_all, namespace):
        self.deleted.append(namespace)
        self.ns.pop(namespace, None)


@pytest.fixture
def pinecone(use, monkeypatch):
    idx = FakeIndex()
    use(vector_backend="pinecone")
    monkeypatch.setattr(vectorstore, "_pinecone_index", lambda: idx)
    return idx


def test_pinecone_backend_end_to_end(client, auth, pinecone):
    doc = upload(client, auth, make_pdf()).json()
    assert f"doc-{doc['id']}" in pinecone.ns and pinecone.ns[f"doc-{doc['id']}"]
    with SessionLocal() as db:  # nothing is stored in the relational DB
        assert all(c.embedding is None for c in db.query(DocumentChunk).filter_by(document_id=doc["id"]))
    b = client.post(f"/api/documents/{doc['id']}/ask", headers=auth, json={"question": "How much notice is needed to terminate?"}).json()
    assert b["status"] == "answered" and b["sources"]
    client.delete(f"/api/documents/{doc['id']}", headers=auth)
    assert pinecone.deleted == [f"doc-{doc['id']}"]


def test_pinecone_scores_align_with_chunks(pinecone, use):
    chunks = [DocumentChunk(id=i, chunk_text=t) for i, t in enumerate(["payment of invoices", "termination notice period"], start=1)]
    vectorstore.index_chunks(7, chunks)
    scores = vectorstore.semantic_scores(7, "termination notice", chunks)
    assert scores[1] > scores[0] and len(scores) == 2


# ---- Redis rate limiter (fakeredis) ----------------------------------------------------------


@pytest.fixture
def redis_limiter(monkeypatch):
    r = fakeredis.FakeRedis()
    monkeypatch.setattr(ratelimit, "_redis_client", r)
    monkeypatch.setattr(get_settings(), "redis_url", "redis://fake")
    return r


def test_redis_limiter_blocks_after_limit_and_reports_retry(redis_limiter):
    assert [ratelimit.hit("u1", 3, 60)[0] for _ in range(5)] == [True, True, True, False, False]
    ok, retry = ratelimit.hit("u1", 3, 60)
    assert not ok and 1 <= retry <= 60
    assert ratelimit.hit("u2", 3, 60)[0]  # keys are independent
    assert redis_limiter.zcard("rl:u1") == 3  # rejected requests are not counted


def test_redis_limiter_is_shared_across_processes(redis_limiter):
    ratelimit.hit("shared", 2, 60)
    ratelimit._events.clear()  # a second worker has its own memory but the same Redis
    ratelimit.hit("shared", 2, 60)
    assert not ratelimit.hit("shared", 2, 60)[0]


def test_limiter_falls_back_to_memory_when_redis_fails(monkeypatch):
    class Broken:
        def pipeline(self, **k):
            raise ConnectionError("down")

    monkeypatch.setattr(ratelimit, "_redis_client", Broken())
    monkeypatch.setattr(get_settings(), "redis_url", "redis://fake")
    assert [ratelimit.hit("k", 2, 60)[0] for _ in range(3)] == [True, True, False]


def test_api_rate_limit_uses_redis_when_configured(client, auth, redis_limiter, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_per_hour", 2)
    codes = [client.get("/api/documents", headers=auth).status_code for _ in range(4)]
    assert codes == [200, 200, 429, 429]


# ---- LLM client: key rotation, usage, JSON -----------------------------------------------------


def reply(text="hi", usage=None, status=200):
    body = {"choices": [{"message": {"content": text}}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(status, json=body, request=httpx.Request("POST", "https://x"))


@pytest.fixture
def real_llm(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_backend", "openrouter")
    monkeypatch.setattr(s, "openrouter_api_key", "key-A")
    monkeypatch.setattr(s, "openrouter_api_key_fallbacks", "")
    monkeypatch.setattr(s, "openrouter_api_key_file", "")
    calls = []

    def install(fn):
        def post(url, headers, json, timeout):
            calls.append(headers["Authorization"])
            return fn(headers["Authorization"], json)

        monkeypatch.setattr(httpx, "post", post)
        return calls

    return install


def test_rejected_key_rotates_to_the_next(real_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "openrouter_api_key_fallbacks", "key-B, key-C")
    calls = real_llm(lambda k, body: reply("ok") if k == "Bearer key-B" else reply(status=401))
    assert llm.complete("s", "u") == "ok" and calls == ["Bearer key-A", "Bearer key-B"]


def test_all_keys_rejected_is_an_llm_error(real_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "openrouter_api_key_fallbacks", "key-B")
    real_llm(lambda k, body: reply(status=401))
    with pytest.raises(llm.LLMError, match="401"):
        llm.complete("s", "u")


def test_key_file_is_reread_on_each_call(real_llm, monkeypatch, tmp_path):
    f = tmp_path / "key"
    monkeypatch.setattr(get_settings(), "openrouter_api_key_file", str(f))
    f.write_text("file-key-1\n")
    calls = real_llm(lambda k, body: reply("ok"))
    llm.complete("s", "u")
    f.write_text("file-key-2\n")  # rotated secret, no restart
    llm.complete("s", "u")
    assert calls == ["Bearer file-key-1", "Bearer file-key-2"]


def test_usage_and_provider_cost_are_captured(real_llm):
    real_llm(lambda k, body: reply("ok", {"prompt_tokens": 120, "completion_tokens": 30, "cost": 0.0042}))
    r = llm.complete_with_usage("s", "u")
    assert (r.prompt_tokens, r.completion_tokens, r.cost_usd) == (120, 30, 0.0042)


def test_cost_is_computed_from_configured_prices(real_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_cost_per_1m_input", 3.0)
    monkeypatch.setattr(get_settings(), "llm_cost_per_1m_output", 15.0)
    real_llm(lambda k, body: reply("ok", {"prompt_tokens": 1000, "completion_tokens": 200}))
    assert llm.complete_with_usage("s", "u").cost_usd == pytest.approx(0.006)


def test_cost_is_unknown_when_nothing_is_configured(real_llm):
    real_llm(lambda k, body: reply("ok", {"prompt_tokens": 10, "completion_tokens": 2}))
    assert llm.complete_with_usage("s", "u").cost_usd is None


@pytest.mark.parametrize(
    "fn,msg",
    [
        (lambda k, b: reply(status=500), "500"),
        (lambda k, b: httpx.Response(200, json={"oops": 1}, request=httpx.Request("POST", "https://x")), "failed"),
    ],
)
def test_provider_errors_become_llm_errors(real_llm, fn, msg):
    real_llm(fn)
    with pytest.raises(llm.LLMError, match=msg):
        llm.complete("s", "u")


def test_missing_key_is_reported(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_backend", "openrouter")
    monkeypatch.setattr(s, "openrouter_api_key", "")
    with pytest.raises(llm.LLMError, match="not set"):
        llm.complete("s", "u")


def test_complete_json_parses_fences_and_retries(monkeypatch):
    replies = iter(["nope", '```json\n{"a": 1}\n```'])
    monkeypatch.setattr(llm, "complete_with_usage", lambda *a, **k: llm.LLMResult(next(replies)))
    assert llm.complete_json("s", "u")[0] == {"a": 1}


def test_complete_json_gives_up_after_one_retry(monkeypatch):
    monkeypatch.setattr(llm, "complete_with_usage", lambda *a, **k: llm.LLMResult("still not json"))
    with pytest.raises(llm.LLMError):
        llm.complete_json("s", "u")


def test_usage_is_stored_with_each_query(client, auth):
    d = upload(client, auth, make_pdf()).json()
    client.post(f"/api/documents/{d['id']}/ask", headers=auth, json={"question": "How much notice is needed to terminate?"})
    from app.models import Query

    with SessionLocal() as db:
        q = db.query(Query).one()
        assert (q.prompt_tokens, q.completion_tokens) == (100, 20)


# ---- production configuration & security headers -----------------------------------------------

GOOD = dict(
    environment="production",
    jwt_secret="x" * 40,
    openrouter_api_key="k",
    force_https=True,
    cors_origins="https://app.example.com",
    embedding_backend="sentence-transformers",
    llm_backend="openrouter",
)


def test_a_correct_production_config_has_no_problems():
    assert check_production(Settings(**GOOD)) == []


def test_development_never_blocks():
    assert check_production(Settings(environment="development")) == []


@pytest.mark.parametrize(
    "override,fragment",
    [
        ({"jwt_secret": "change-me-in-production"}, "JWT_SECRET"),
        ({"jwt_secret": "short"}, "JWT_SECRET"),
        ({"llm_backend": "fake"}, "fake"),
        ({"openrouter_api_key": ""}, "OPENROUTER_API_KEY"),
        ({"cors_origins": "*"}, "CORS"),
        ({"force_https": False}, "FORCE_HTTPS"),
        ({"storage_backend": "s3", "s3_bucket": ""}, "S3_BUCKET"),
        ({"embedding_backend": "hashing"}, "hashing"),
    ],
)
def test_each_unsafe_production_setting_is_reported(override, fragment):
    problems = check_production(Settings(**{**GOOD, **override}))
    assert any(fragment in p for p in problems), problems


def test_api_responses_carry_security_headers(client, auth):
    r = client.get("/api/documents", headers=auth)
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store" and r.headers["Referrer-Policy"] == "no-referrer"


def test_token_for_a_deleted_user_is_rejected(client):
    h = signup(client, "gone@example.com")
    from app.models import User

    with SessionLocal() as db:
        db.delete(db.query(User).filter_by(email="gone@example.com").one())
        db.commit()
    assert client.get("/api/auth/me", headers=h).status_code == 401
