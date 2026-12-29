import pytest

from tests.conftest import docx_with, set_role, signup, upload

CONTRACT = docx_with(
    "1. Fees",
    "The Client shall pay Acme Corp $12,500 within thirty (30) days of receipt of each invoice.",
    "2. Termination",
    "Either party may terminate this Agreement on sixty (60) days written notice.",
)


@pytest.fixture
def team(client):
    """admin (first user), plus a client user and a second user we can re-role."""
    return {
        "admin": signup(client, "admin@example.com"),
        "client": signup(client, "client@example.com"),
        "other": signup(client, "other@example.com"),
    }


def test_first_user_is_admin_and_later_users_are_clients(client, team):
    assert client.get("/api/auth/me", headers=team["admin"]).json()["role"] == "admin"
    me = client.get("/api/auth/me", headers=team["client"]).json()
    assert me["role"] == "client" and me["can_upload"] and not me["can_share"] and not me["is_admin"]


def test_admin_endpoints_are_admin_only(client, team):
    for path in ("/api/admin/users", "/api/admin/audit", "/api/admin/metrics"):
        assert client.get(path, headers=team["client"]).status_code == 403
        assert client.get(path, headers=team["admin"]).status_code == 200


def test_role_changes_validate_and_protect_the_admin(client, team):
    admin_id = client.get("/api/auth/me", headers=team["admin"]).json()["id"]
    assert client.patch(f"/api/admin/users/{admin_id}", headers=team["admin"], json={"role": "viewer"}).status_code == 400
    uid = client.get("/api/auth/me", headers=team["other"]).json()["id"]
    assert client.patch(f"/api/admin/users/{uid}", headers=team["admin"], json={"role": "emperor"}).status_code == 422
    assert client.patch("/api/admin/users/999", headers=team["admin"], json={"role": "lawyer"}).status_code == 404


def test_paralegal_can_query_shared_docs_but_not_upload_or_delete(client, team):
    set_role(client, team["admin"], "other@example.com", "lawyer")
    doc = upload(client, team["other"], CONTRACT, "c.docx").json()
    set_role(client, team["admin"], "client@example.com", "paralegal")
    h = team["client"]

    assert client.get("/api/documents", headers=h).json() == []  # nothing shared yet
    assert client.get(f"/api/documents/{doc['id']}", headers=h).status_code == 404
    assert upload(client, h, CONTRACT, "c.docx").status_code == 403

    r = client.post(f"/api/documents/{doc['id']}/access", headers=team["other"], json={"email": "client@example.com"})
    assert r.status_code == 201
    assert [d["id"] for d in client.get("/api/documents", headers=h).json()] == [doc["id"]]
    assert client.post(f"/api/documents/{doc['id']}/ask", headers=h, json={"question": "How much notice to terminate?"}).status_code == 200
    assert client.delete(f"/api/documents/{doc['id']}", headers=h).status_code == 403
    assert client.get(f"/api/documents/{doc['id']}/file", headers=h).status_code == 200

    # revoking removes access again
    uid = client.get("/api/auth/me", headers=h).json()["id"]
    assert client.delete(f"/api/documents/{doc['id']}/access/{uid}", headers=team["other"]).status_code == 204
    assert client.get(f"/api/documents/{doc['id']}", headers=h).status_code == 404


def test_clients_cannot_be_granted_access_and_cannot_share(client, team):
    doc = upload(client, team["client"], CONTRACT, "c.docx").json()
    r = client.post(f"/api/documents/{doc['id']}/access", headers=team["client"], json={"email": "other@example.com"})
    assert r.status_code == 403  # clients can't share
    set_role(client, team["admin"], "other@example.com", "lawyer")
    set_role(client, team["admin"], "client@example.com", "lawyer")
    # now a lawyer owner tries to share with a plain client
    third = signup(client, "third@example.com")
    r = client.post(f"/api/documents/{doc['id']}/access", headers=team["client"], json={"email": "third@example.com"})
    assert r.status_code == 400 and "Clients" in r.json()["detail"]
    assert third


def test_viewer_gets_redacted_view_and_no_download(client, team):
    set_role(client, team["admin"], "client@example.com", "lawyer")
    doc = upload(client, team["client"], CONTRACT, "c.docx", counterparty="Acme Corp").json()
    set_role(client, team["admin"], "other@example.com", "viewer")
    assert client.post(f"/api/documents/{doc['id']}/access", headers=team["client"], json={"email": "other@example.com"}).status_code == 201
    v = team["other"]

    listed = client.get("/api/documents", headers=v).json()[0]
    assert listed["counterparty"] == "[redacted]"
    r = client.post(f"/api/documents/{doc['id']}/ask", headers=v, json={"question": "How much does Acme Corp pay? What fees apply?"})
    assert r.status_code == 200, r.text
    blob = r.text
    assert "Acme" not in blob and "12,500" not in blob
    assert client.get(f"/api/documents/{doc['id']}/file", headers=v).status_code == 403
    assert client.post("/api/documents", headers=v, files={"file": ("c.docx", CONTRACT)}).status_code == 403

    # the lawyer still sees the real thing
    owner_view = client.get("/api/documents", headers=team["client"]).json()[0]
    assert owner_view["counterparty"] == "Acme Corp"


def test_admin_can_open_any_document_and_it_is_audited(client, team):
    doc = upload(client, team["client"], CONTRACT, "c.docx").json()
    assert client.get(f"/api/documents/{doc['id']}", headers=team["admin"]).status_code == 200
    log = client.get("/api/admin/audit?action=admin_access", headers=team["admin"]).json()
    assert log and log[0]["document_id"] == doc["id"]
    assert [d["id"] for d in client.get("/api/documents", headers=team["admin"]).json()] == [doc["id"]]


def test_other_users_cannot_touch_someone_elses_document(client, team):
    doc = upload(client, team["client"], CONTRACT, "c.docx").json()
    h = team["other"]
    assert client.get(f"/api/documents/{doc['id']}", headers=h).status_code == 404
    assert client.get(f"/api/documents/{doc['id']}/file", headers=h).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}", headers=h).status_code == 404
    assert client.get(f"/api/documents/{doc['id']}/conversation", headers=h).status_code == 404
