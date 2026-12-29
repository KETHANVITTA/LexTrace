import pytest

from app.services import llm
from tests.conftest import contract_docx, docx_with, set_role, signup, upload


@pytest.fixture
def pair(client, auth):
    a = upload(client, auth, contract_docx(), "v1.docx").json()
    b = upload(
        client,
        auth,
        contract_docx(
            fees="The Client shall pay all undisputed invoices within forty-five (45) days of receipt.",
            term="Either party may terminate this Agreement upon ninety (90) days written notice.",
            conf=None,
            liability="The Supplier accepts unlimited liability for all losses.",
        ),
        "v2.docx",
    ).json()
    return a, b


def run(client, auth, a, b, **extra):
    return client.post("/api/compare", headers=auth, json={"base_id": a["id"], "revised_id": b["id"], **extra})


def test_compare_two_versions(client, auth, pair):
    r = run(client, auth, *pair)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["counts"]["modified"] == 2 and body["counts"]["added"] == 1 and body["counts"]["removed"] == 1
    assert any("thirty (30) days \u2192 forty-five (45) days" in c for c in body["key_changes"])
    assert body["summary"] and body["summary_source"] == "ai"
    statuses = {row["label"]: row["status"] for row in body["rows"]}
    assert statuses["Limitation of Liability"] == "added" and statuses["Confidentiality"] == "removed"
    added = next(row for row in body["rows"] if row["status"] == "added")
    assert added["impact"] == "high"


def test_compare_without_ai_uses_rule_summary(client, auth, pair):
    body = run(client, auth, *pair, ai_summary=False).json()
    assert body["summary_source"] == "rules" and "modified" in body["summary"]


def test_ai_summary_that_invents_a_number_is_discarded(client, auth, pair, monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda *a, **k: "Payment moved from 30 to 99 days.")
    body = run(client, auth, *pair).json()
    assert body["summary_source"] == "rules"


def test_llm_failure_falls_back_to_rules(client, auth, pair, monkeypatch):
    def boom(*a, **k):
        raise llm.LLMError("down")

    monkeypatch.setattr(llm, "complete", boom)
    r = run(client, auth, *pair)
    assert r.status_code == 200 and r.json()["summary_source"] == "rules"


def test_identical_versions_report_no_differences(client, auth):
    a = upload(client, auth, contract_docx(), "a.docx").json()
    b = upload(client, auth, contract_docx(), "b.docx").json()
    body = run(client, auth, a, b).json()
    assert body["key_changes"] == [] and body["summary"] == "No differences found."


def test_cannot_compare_a_document_with_itself(client, auth, pair):
    assert run(client, auth, pair[0], pair[0]).status_code == 400


def test_cannot_compare_someone_elses_document(client, auth, pair):
    other = signup(client, "z@example.com")
    mine = upload(client, other, contract_docx(), "mine.docx").json()
    assert run(client, other, pair[0], mine).status_code == 404
    assert run(client, other, mine, pair[1]).status_code == 404


def test_compare_is_audited(client, auth, pair):
    run(client, auth, *pair)
    log = client.get("/api/admin/audit?action=doc_compare", headers=auth).json()
    assert log and log[0]["details"]["revised_id"] == pair[1]["id"]


def test_viewer_comparison_is_redacted(client, auth):
    viewer = signup(client, "v@example.com")
    set_role(client, auth, "v@example.com", "viewer")
    a = upload(client, auth, docx_with("1. Fees", "Pay Acme Corp $12,500 within 30 days."), "a.docx", counterparty="Acme Corp").json()
    b = upload(client, auth, docx_with("1. Fees", "Pay Acme Corp $15,000 within 30 days."), "b.docx", counterparty="Acme Corp").json()
    for d in (a, b):
        client.post(f"/api/documents/{d['id']}/access", headers=auth, json={"email": "v@example.com"})
    r = client.post("/api/compare", headers=viewer, json={"base_id": a["id"], "revised_id": b["id"]})
    assert r.status_code == 200
    assert "Acme" not in r.text and "12,500" not in r.text and "15,000" not in r.text
