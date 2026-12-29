"""Text extraction. Returns a list of Block(page, text, heading flag) preserving page boundaries.

Pages with no extractable text (scans) are read with Tesseract OCR when OCR_ENABLED is true.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from ..config import get_settings


class ExtractionError(ValueError):
    pass


@dataclass
class Block:
    page: int | None
    text: str
    is_heading: bool = False


_MIN_TEXT_CHARS = 20  # fewer characters than this on a page means it is probably an image


def _ocr_page(page) -> str:
    import pytesseract

    s = get_settings()
    img = page.to_image(resolution=200).original
    return pytesseract.image_to_string(img, lang=s.ocr_language)


def extract_pdf(path: Path) -> tuple[list[Block], int]:
    import pdfplumber

    s = get_settings()
    blocks: list[Block] = []
    ocr_pages = 0
    try:
        with pdfplumber.open(path) as pdf:
            page_count = len(pdf.pages)
            for i, page in enumerate(pdf.pages, start=1):
                text = page.extract_text() or ""
                if len(text.strip()) < _MIN_TEXT_CHARS and s.ocr_enabled and ocr_pages < s.ocr_max_pages:
                    text = _ocr_page(page)
                    ocr_pages += 1
                for para in _paragraphs(text):
                    blocks.append(Block(page=i, text=para))
    except ExtractionError:
        raise
    except Exception as exc:  # corrupt / encrypted / not a PDF / OCR engine missing
        if exc.__class__.__name__ == "TesseractNotFoundError":
            raise ExtractionError("This PDF is scanned and the OCR engine (Tesseract) isn't installed on the server.") from exc
        raise ExtractionError(f"Could not read this PDF: {exc}") from exc
    if not any(b.text.strip() for b in blocks):
        hint = "" if s.ocr_enabled else " Scanned PDFs need OCR, which is turned off."
        raise ExtractionError("No text found in this PDF." + hint)
    return blocks, page_count


def extract_docx(path: Path) -> tuple[list[Block], int]:
    import docx

    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise ExtractionError(f"Could not read this DOCX: {exc}") from exc
    blocks: list[Block] = []
    for p in document.paragraphs:
        text = p.text.strip()
        if text:
            blocks.append(Block(page=None, text=text, is_heading=(p.style.name or "").lower().startswith("heading")))
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                blocks.append(Block(page=None, text=" | ".join(cells)))
    if not blocks:
        raise ExtractionError("This DOCX has no text.")
    return blocks, 0  # DOCX has no fixed pagination


def extract(path: Path, file_type: str) -> tuple[list[Block], int]:
    return extract_pdf(path) if file_type == "pdf" else extract_docx(path)


def _paragraphs(text: str) -> list[str]:
    """Split page text into paragraphs. pdfplumber gives single newlines inside a
    paragraph, so we start a new paragraph at blank lines or at numbered clause lines."""
    out: list[str] = []
    cur: list[str] = []
    clause_start = re.compile(r"^(\d+(\.\d+)*[.)]?\s+\S|\([a-z0-9]+\)\s+\S|ARTICLE\s+\w+|Section\s+\d)", re.I)
    for line in text.splitlines():
        line = line.strip()
        if not line:
            if cur:
                out.append(" ".join(cur))
                cur = []
            continue
        if clause_start.match(line):
            if cur:
                out.append(" ".join(cur))
                cur = []
            if len(line.split()) <= 8 and not line.endswith((".", ";", ":", ",")) and not re.match(r"^\([a-z0-9]+\)", line):
                out.append(line)  # a short numbered line is a heading: keep it separate from the body
                continue
        cur.append(line)
    if cur:
        out.append(" ".join(cur))
    return out
