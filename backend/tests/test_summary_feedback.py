import json

import pytest

from app.services import llm, summary
from tests.conftest import contract_docx, docx_with, set_role, signup, upload

RISKY = contract_docx(
    liability="The Supplier accepts unlimited liability for all losses. This Agreement shall automatically renew each year."
)


@pytest.fixture
def doc(client, auth):
    return upload(client, auth, RISKY, "msa.docx").json()


def gen(client, auth, doc):
    return client.post(f"/api/documents/{doc['id']}/summary", headers=auth)


def llm_returns(monkeypatch, payload):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    monkeypatch.setattr(llm, "complete_with_usage", lambda *a, **k: llm.LLMResult(text))


def test_summary_has_text_verified_obligations_and_rule_risks(client, auth, doc):
    r = gen(client, auth, doc)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["executive_summary"]
    assert b["obligations"] and all(o["verified"] for o in b["obligations"])
    keys = {(x["title"], x["source"]) for x in b["risks"]}
    assert ("Unlimited liability", "rules") in keys and ("Automatic renewal", "rules") in keys
    assert b["risks"][0]["severity"] == "high"
    assert b["stats"]["clauses"] >= 5


def test_summary_is_cached_and_regenerated_on_request(client, auth, doc):
    assert client.get(f"/api/documents/{doc['id']}/summary", headers=auth).status_code == 404
    first = gen(client, auth, doc).json()
    cached = client.get(f"/api/documents/{doc['id']}/summary", headers=auth).json()
    assert cached["executive_summary"] == first["executive_summary"]
    assert gen(client, auth, doc).status_code == 200  # regenerate replaces the cached row


def test_fabricated_quote_is_marked_unverified_not_hidden(client, auth, doc, monkeypatch):
    llm_returns(
        monkeypatch,
        {
            "executive_summary": "ok",
            "risks": [],
            "obligations": [
                {
                    "party": "Supplier",
                    "obligation": "Deliver by air",
                    "consequence": "",
                    "quote": "The Supplier shall deliver all goods by air freight within two days",
                    "page": 1,
                }
            ],
        },
    )
    o = gen(client, auth, doc).json()["obligations"][0]
    assert o["verified"] is False


def test_real_quote_is_verified(client, auth, doc, monkeypatch):
    llm_returns(
        monkeypatch,
        {
            "executive_summary": "ok",
            "risks": [],
            "obligations": [
                {
                    "party": "Client",
                    "obligation": "Pay invoices",
                    "consequence": "",
                    "quote": "pay all undisputed invoices within thirty (30) days of receipt",
                    "page": 1,
                }
            ],
        },
    )
    assert gen(client, auth, doc).json()["obligations"][0]["verified"] is True


def test_ai_risk_with_invalid_severity_is_normalised_and_deduplicated(client, auth, doc, monkeypatch):
    llm_returns(
        monkeypatch,
        {
            "executive_summary": "ok",
            "obligations": [],
            "risks": [
                {
                    "title": "Unlimited liability",
                    "severity": "catastrophic",
                    "reason": "dup of rule",
                    "quote": "unlimited liability for all losses",
                },
                {"title": "Odd clause", "severity": "catastrophic", "reason": "x", "quote": "keep Confidential Information secret"},
            ],
        },
    )
    risks = gen(client, auth, doc).json()["risks"]
    assert sum(r["title"] == "Unlimited liability" for r in risks) == 1  # rule version wins
    odd = next(r for r in risks if r["title"] == "Odd clause")
    assert odd["severity"] == "medium" and odd["source"] == "ai" and odd["verified"]


def test_json_in_code_fences_and_one_retry(client, auth, doc, monkeypatch):
    replies = iter(["not json at all", '```json\n{"executive_summary": "fenced", "obligations": [], "risks": []}\n```'])
    monkeypatch.setattr(llm, "complete_with_usage", lambda *a, **k: llm.LLMResult(next(replies)))
    assert gen(client, auth, doc).json()["executive_summary"] == "fenced"


def test_unreadable_llm_reply_is_a_502_and_audited(client, auth, doc, monkeypatch):
    llm_returns(monkeypatch, "I cannot help with that.")
    assert gen(client, auth, doc).status_code == 502
    assert client.get("/api/admin/audit?action=llm_error", headers=auth).json()


def test_long_documents_are_summarised_in_parts(client, auth, monkeypatch):
    monkeypatch.setattr(summary, "DIRECT_TOKENS", 60)
    monkeypatch.setattr(summary, "PART_TOKENS", 40)
    d = upload(client, auth, contract_docx(), "long.docx").json()
    b = gen(client, auth, d).json()
    assert b["stats"]["parts"] > 1 and b["executive_summary"]


def test_summary_is_private_and_redacted_for_viewers(client, auth):
    d = upload(
        client, auth, docx_with("1. Fees", "The Client shall pay Acme Corp $12,500 within thirty days."), "a.docx", counterparty="Acme Corp"
    ).json()
    gen(client, auth, d)
    outsider = signup(client, "o@example.com")
    assert client.get(f"/api/documents/{d['id']}/summary", headers=outsider).status_code == 404
    set_role(client, auth, "o@example.com", "viewer")
    client.post(f"/api/documents/{d['id']}/access", headers=auth, json={"email": "o@example.com"})
    text = client.get(f"/api/documents/{d['id']}/summary", headers=outsider).text
    assert "Acme" not in text and "12,500" not in text


def test_summary_waits_for_processing_documents(client, auth, doc):
    from app.db import SessionLocal
    from app.models import Document

    with SessionLocal() as db:
        db.get(Document, doc["id"]).status = "processing"
        db.commit()
    assert gen(client, auth, doc).status_code == 409


# ---- feedback ------------------------------------------------------------------------------


@pytest.fixture
def answered(client, auth, doc):
    return client.post(f"/api/documents/{doc['id']}/ask", headers=auth, json={"question": "How long to pay invoices?"}).json()


def rate(client, h, qid, rating="helpful", **kw):
    return client.put(f"/api/queries/{qid}/feedback", headers=h, json={"rating": rating, **kw})


@pytest.mark.parametrize("rating", ["helpful", "partially_helpful", "not_helpful"])
def test_rating_is_stored(client, auth, answered, rating):
    r = rate(client, auth, answered["id"], rating, comment="  because  ")
    assert r.status_code == 200 and r.json() == {"query_id": answered["id"], "rating": rating, "comment": "because"}


def test_rating_can_be_changed_and_shows_in_history(client, auth, doc, answered):
    rate(client, auth, answered["id"], "helpful")
    rate(client, auth, answered["id"], "not_helpful", comment="wrong clause")
    convo = client.get(f"/api/documents/{doc['id']}/conversation", headers=auth).json()
    assert convo["queries"][0]["my_feedback"] == {"query_id": answered["id"], "rating": "not_helpful", "comment": "wrong clause"}


def test_invalid_rating_and_long_comment_rejected(client, auth, answered):
    assert rate(client, auth, answered["id"], "meh").status_code == 422
    assert rate(client, auth, answered["id"], "helpful", comment="x" * 1001).status_code == 422


def test_cannot_rate_someone_elses_answer(client, auth, answered):
    other = signup(client, "o@example.com")
    assert rate(client, other, answered["id"]).status_code == 404
    assert rate(client, auth, 9999).status_code == 404


def test_rating_after_access_is_revoked_fails(client, auth, doc):
    p = signup(client, "p@example.com")
    set_role(client, auth, "p@example.com", "paralegal")
    client.post(f"/api/documents/{doc['id']}/access", headers=auth, json={"email": "p@example.com"})
    q = client.post(f"/api/documents/{doc['id']}/ask", headers=p, json={"question": "How long to pay invoices?"}).json()
    uid = client.get("/api/auth/me", headers=p).json()["id"]
    client.delete(f"/api/documents/{doc['id']}/access/{uid}", headers=auth)
    assert rate(client, p, q["id"]).status_code == 404


def test_admin_sees_where_the_assistant_struggles(client, auth, doc):
    for question in (
        "What is the cap on liability for payment?",
        "What happens to the payment on termination?",
        "How long to pay invoices?",
    ):
        q = client.post(f"/api/documents/{doc['id']}/ask", headers=auth, json={"question": question}).json()
        rate(client, auth, q["id"], "not_helpful" if "payment" in question else "helpful", comment="bad" if "payment" in question else None)
    r = client.get("/api/admin/feedback", headers=auth).json()
    assert r["total"] == 3 and len(r["recent_unhelpful"]) == 2
    assert any(t["term"] == "pay" and t["count"] == 2 for t in r["recurring_terms_in_unhelpful_questions"])
    assert r["by_answer_status"]["answered"]["not_helpful"] == 2
    assert client.get("/api/admin/feedback", headers=signup(client, "n@example.com")).status_code == 403
