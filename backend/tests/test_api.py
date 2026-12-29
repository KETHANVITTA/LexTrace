import io

from tests.conftest import signup


def upload(client, auth, data, name="msa.pdf"):
    return client.post("/api/documents", headers=auth, files={"file": (name, io.BytesIO(data))})


def test_register_login_me(client):
    h = signup(client)
    assert client.get("/api/auth/me", headers=h).json()["email"] == "a@example.com"
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "correct-horse-1"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong-password"}).status_code == 401
    dup = client.post("/api/auth/register", json={"email": "A@example.com", "password": "correct-horse-1"})
    assert dup.status_code == 409


def test_requires_auth(client):
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_upload_pdf_and_ask(client, auth, pdf_bytes):
    r = upload(client, auth, pdf_bytes)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["page_count"] == 2 and doc["file_type"] == "pdf"

    r = client.post(f"/api/documents/{doc['id']}/ask", headers=auth, json={"question": "When must invoices be paid?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["llm_response"]
    assert body["sources"], "answers must carry sources"
    top = body["sources"][0]
    assert top["page_number"] in (1, 2)
    assert "thirty" in " ".join(s["quote"] for s in body["sources"]).lower()

    convo = client.get(f"/api/documents/{doc['id']}/conversation", headers=auth).json()
    assert len(convo["queries"]) == 1


def test_upload_docx(client, auth, docx_bytes):
    r = upload(client, auth, docx_bytes, "nda.docx")
    assert r.status_code == 201, r.text
    assert r.json()["file_type"] == "docx"


def test_upload_validation(client, auth, pdf_bytes):
    assert upload(client, auth, b"hello", "notes.txt").status_code == 415
    assert upload(client, auth, b"not really a pdf", "fake.pdf").status_code == 400
    assert upload(client, auth, b"", "empty.pdf").status_code == 400
    # path traversal in filename is neutralised
    r = upload(client, auth, pdf_bytes, "../../etc/evil.pdf")
    assert r.status_code == 201 and r.json()["name"] == "evil.pdf"


def test_documents_are_private_to_owner(client, auth, pdf_bytes):
    doc = upload(client, auth, pdf_bytes).json()
    other = signup(client, "b@example.com")
    assert client.get("/api/documents", headers=other).json() == []
    assert client.get(f"/api/documents/{doc['id']}", headers=other).status_code == 404
    assert client.post(f"/api/documents/{doc['id']}/ask", headers=other, json={"question": "hi"}).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}", headers=other).status_code == 404


def test_delete_document(client, auth, pdf_bytes):
    doc = upload(client, auth, pdf_bytes).json()
    assert client.delete(f"/api/documents/{doc['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/documents/{doc['id']}", headers=auth).status_code == 404


def test_query_is_cleaned_and_truncated(client, auth, pdf_bytes):
    doc = upload(client, auth, pdf_bytes).json()
    r = client.post(
        f"/api/documents/{doc['id']}/ask", headers=auth, json={"question": "payment terms\x00 " + " ".join(f"term{i}" for i in range(200))}
    )
    assert r.status_code == 200
    assert len(r.json()["user_query"]) <= 500 and "\x00" not in r.json()["user_query"]
