"""Concurrent load test for a running Clause API.

    python loadtest/load_test.py run --url http://localhost:8000 --users 10 --uploads 100 --queries 200 --concurrency 50
    python loadtest/load_test.py run --existing loadtest@example.com:LoadTest-pass-1 --doc-range 1-10000 --uploads 0 --queries 500

Start the server with high limits, otherwise you'll measure the rate limiter:
    AUTH_RATE_LIMIT_PER_HOUR=100000 RATE_LIMIT_PER_HOUR=1000000 LLM_BACKEND=fake uvicorn app.main:app --workers 4

With LLM_BACKEND=fake this measures OUR service (upload, extraction, chunking, retrieval, validation, database).
Real answers add the LLM provider's latency, which this tool can't predict.
Exit code is 1 if the error rate or p95 latency exceeds the budget.
"""
import argparse
import io
import random
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

QUESTIONS = [
    "How many days does the client have to pay invoices?",
    "How much notice is needed to terminate the agreement?",
    "What is the limitation of liability?",
    "How long do the confidentiality obligations last?",
    "Which law governs this agreement?",
    "What interest applies to late payments?",
]


def make_docx(n: int) -> bytes:
    import docx

    d = docx.Document()
    for title, body in [
        ("1. Fees", f"The Client shall pay all undisputed invoices within {30 + n % 30} days of receipt. Late payments accrue interest at 1.5% per month."),
        ("2. Termination", "Either party may terminate this Agreement upon sixty (60) days written notice."),
        ("3. Confidentiality", "Each party shall keep Confidential Information secret for five (5) years after termination."),
        ("4. Limitation of Liability", "Neither party's aggregate liability shall exceed the fees paid in the preceding twelve months."),
        ("5. Governing Law", "This Agreement is governed by the laws of the State of Delaware."),
    ]:
        d.add_heading(title, level=2)
        d.add_paragraph(body)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def timed(fn):
    t = time.perf_counter()
    try:
        status = fn()
    except Exception as exc:  # connection errors, timeouts
        status = type(exc).__name__
    return (time.perf_counter() - t) * 1000, status


def pct(values, p):
    return sorted(values)[min(len(values) - 1, int(round(p * (len(values) - 1))))] if values else float("nan")


def report(name, results, wall, budget_p95, max_err):
    lat = [ms for ms, s in results if s in (200, 201)]
    codes = Counter(s for _, s in results)
    errors = sum(n for s, n in codes.items() if s not in (200, 201))
    rate = errors / len(results) if results else 0
    ok = rate <= max_err and (not lat or pct(lat, 0.95) <= budget_p95)
    print(f"\n{name}: {len(results)} requests in {wall:.1f}s = {len(results) / wall:.1f} req/s, errors {errors} ({rate:.1%}) {dict(codes)}")
    if lat:
        print(f"  latency ms  p50 {pct(lat, .5):.0f}  p95 {pct(lat, .95):.0f}  p99 {pct(lat, .99):.0f}  max {max(lat):.0f}  mean {statistics.mean(lat):.0f}")
    print(f"  {'PASS' if ok else 'FAIL'} (budget: errors <= {max_err:.0%}, p95 <= {budget_p95:.0f} ms)")
    return ok


def run(a):
    client = httpx.Client(base_url=a.url, timeout=60, limits=httpx.Limits(max_connections=a.concurrency * 2))
    tokens: list[str] = []
    if a.existing:
        email, pw = a.existing.split(":", 1)
        r = client.post("/api/auth/login", json={"email": email, "password": pw})
        r.raise_for_status()
        tokens = [r.json()["access_token"]]
    else:
        stamp = int(time.time())
        for i in range(a.users):
            r = client.post("/api/auth/register", json={"email": f"load{stamp}-{i}@example.com", "password": "LoadTest-pass-1"})
            r.raise_for_status()
            tokens.append(r.json()["access_token"])
        # first account on an empty database is admin; everyone else is a client, who can upload and query their own documents
    owners: dict[int, str] = {}  # doc id -> token
    all_ok = True

    if a.doc_range:
        lo, hi = map(int, a.doc_range.split("-"))
        owners = {i: tokens[0] for i in range(lo, hi + 1)}

    if a.uploads:
        payloads = [make_docx(i) for i in range(20)]

        def upload(i):
            tok = tokens[i % len(tokens)]
            ms, status = timed(lambda: _up(client, tok, payloads[i % 20], i, owners))
            return ms, status

        t = time.perf_counter()
        with ThreadPoolExecutor(a.concurrency) as pool:
            res = list(pool.map(upload, range(a.uploads)))
        all_ok &= report(f"UPLOAD x{a.uploads} ({a.concurrency} concurrent)", res, time.perf_counter() - t, a.upload_p95_ms, a.max_error_rate)

    if a.queries and owners:
        ids = list(owners)

        def ask(i):
            doc = random.choice(ids)
            q = random.choice(QUESTIONS)
            return timed(lambda: client.post(f"/api/documents/{doc}/ask", headers={"Authorization": f"Bearer {owners[doc]}"}, json={"question": q}).status_code)

        t = time.perf_counter()
        with ThreadPoolExecutor(a.concurrency) as pool:
            res = list(pool.map(ask, range(a.queries)))
        all_ok &= report(f"Q&A x{a.queries} ({a.concurrency} concurrent)", res, time.perf_counter() - t, a.query_p95_ms, a.max_error_rate)
    elif a.queries:
        print("no documents to query (upload some or pass --doc-range)")
        all_ok = False
    return 0 if all_ok else 1


def _up(client, token, data, i, owners):
    r = client.post("/api/documents", headers={"Authorization": f"Bearer {token}"}, files={"file": (f"load-{i}.docx", data)})
    if r.status_code == 201:
        owners[r.json()["id"]] = token
    return r.status_code


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--url", default="http://localhost:8000")
    r.add_argument("--users", type=int, default=10)
    r.add_argument("--uploads", type=int, default=100)
    r.add_argument("--queries", type=int, default=50)
    r.add_argument("--concurrency", type=int, default=50)
    r.add_argument("--existing", help="email:password of an existing account (use with --doc-range)")
    r.add_argument("--doc-range", help="ids of documents owned by --existing, e.g. 1-10000")
    r.add_argument("--upload-p95-ms", type=float, default=5000)
    r.add_argument("--query-p95-ms", type=float, default=3000)
    r.add_argument("--max-error-rate", type=float, default=0.01)
    sys.exit(run(p.parse_args()))
