import io
import os
import tempfile

_tmp = tempfile.mkdtemp()
_db_url = f"sqlite:///{_tmp}/test.db"
if os.environ.get("TEST_DB") == "postgres":  # run the whole suite on a real PostgreSQL (embedded via pgserver)
    import pgserver

    _pg = pgserver.get_server(tempfile.mkdtemp())
    _db_url = _pg.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
os.environ.update(
    DATABASE_URL=_db_url,
    STORAGE_DIR=f"{_tmp}/files",
    LLM_BACKEND="fake",
    EMBEDDING_BACKEND="hashing",
    JWT_SECRET="test-secret",
)

import docx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from reportlab.lib.pagesizes import letter  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

PAGE_1 = [
    "SERVICES AGREEMENT",
    "1. Payment Terms",
    "The Client shall pay all undisputed invoices within thirty (30) days of receipt.",
    "Late payments accrue interest at 1.5% per month.",
]
PAGE_2 = [
    "2. Termination",
    "Either party may terminate this Agreement for convenience upon sixty (60) days written notice.",
    "3. Limitation of Liability",
    "Neither party's aggregate liability shall exceed the fees paid in the preceding twelve months.",
]


def make_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for page in (PAGE_1, PAGE_2):
        y = 740
        for line in page:
            c.drawString(72, y, line)
            y -= 24
        c.showPage()
    c.save()
    return buf.getvalue()


def make_docx() -> bytes:
    d = docx.Document()
    d.add_heading("1. Confidentiality", level=1)
    d.add_paragraph("Each party shall keep the other party's Confidential Information secret for five years.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def fresh_db():
    from app.services import ratelimit

    ratelimit.reset()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def signup(client, email="a@example.com") -> dict:
    r = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-1"})
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth(client):
    return signup(client)


@pytest.fixture
def pdf_bytes():
    return make_pdf()


@pytest.fixture
def docx_bytes():
    return make_docx()


def docx_with(*paragraphs: str) -> bytes:
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def upload(client, headers, data, name="msa.pdf", **form):
    return client.post("/api/documents", headers=headers, files={"file": (name, io.BytesIO(data))}, data=form)


def set_role(client, admin_headers, user_email, role):
    users = client.get("/api/admin/users", headers=admin_headers).json()
    uid = next(u["id"] for u in users if u["email"] == user_email)
    r = client.patch(f"/api/admin/users/{uid}", headers=admin_headers, json={"role": role})
    assert r.status_code == 200, r.text
    return uid


def make_scanned_pdf(lines=None) -> bytes:
    """A PDF whose only content is a picture of text, so extraction needs OCR."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader

    lines = lines or [
        "1. Payment Terms",
        "The Client shall pay all invoices within thirty days of receipt.",
        "2. Termination",
        "Either party may terminate on sixty days written notice.",
    ]
    img = Image.new("L", (1700, 2200), 255)
    d, f, y = ImageDraw.Draw(img), ImageFont.load_default(size=44), 200
    for line in lines:
        d.text((150, y), line, fill=0, font=f)
        y += 120
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(612, 792))
    c.drawImage(ImageReader(img), 0, 0, 612, 792)
    c.showPage()
    c.save()
    return buf.getvalue()


def make_blank_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.showPage()
    c.save()
    return buf.getvalue()


def contract_docx(**overrides) -> bytes:
    """A small structured contract; keyword args replace a clause body (keys: fees, term, liability, law, conf)."""
    body = {
        "fees": "The Client shall pay all undisputed invoices within thirty (30) days of receipt.",
        "term": "Either party may terminate this Agreement upon sixty (60) days written notice.",
        "conf": "Each party shall keep Confidential Information secret for five (5) years.",
        "law": "This Agreement is governed by the laws of the State of Delaware.",
    }
    body.update(overrides)
    d = docx.Document()
    d.add_heading("Services Agreement", level=1)
    for title, key in (
        ("1. Fees and Payment", "fees"),
        ("2. Termination", "term"),
        ("3. Confidentiality", "conf"),
        ("4. Governing Law", "law"),
        ("5. Limitation of Liability", "liability"),
    ):
        if key in body and body[key] is not None:
            d.add_heading(title, level=2)
            d.add_paragraph(body[key])
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
