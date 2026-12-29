"""Section-aware chunking: ~400-600 tokens per chunk with ~100 token overlap.

Token counts are approximated as words * 1.33 (no tokenizer download needed).
Each chunk keeps the page where it starts and the most recent section header.
"""

import re
from dataclasses import dataclass

from .extract import Block

TARGET_TOKENS = 500
MAX_TOKENS = 600
OVERLAP_TOKENS = 100

_HEADER = re.compile(r"^((ARTICLE|SECTION)\s+[IVXLC\d]+\b.*|\d+(\.\d+)*[.)]?\s+[A-Z][^.!?]{2,80}|[A-Z][A-Z \-&,/]{3,80})$")


def approx_tokens(text: str) -> int:
    return int(len(text.split()) * 1.33) + 1


def looks_like_header(text: str) -> bool:
    t = text.strip()
    return len(t) <= 90 and bool(_HEADER.match(t))


@dataclass
class Chunk:
    index: int
    text: str
    page: int | None
    section: str | None
    tokens: int


def chunk_blocks(blocks: list[Block]) -> list[Chunk]:
    # 1) Flatten blocks into (page, section, text) units no larger than ~400 tokens.
    unit_words = int((TARGET_TOKENS - OVERLAP_TOKENS) / 1.33)
    units: list[tuple[int | None, str | None, str]] = []
    section: str | None = None
    for b in blocks:
        if b.is_heading or looks_like_header(b.text):
            section = b.text.strip()[:255]
        words = b.text.split()
        for i in range(0, len(words), unit_words):
            units.append((b.page, section, " ".join(words[i : i + unit_words])))

    # 2) Pack units into chunks. Each new chunk starts with the tail of the previous one.
    overlap_words = int(OVERLAP_TOKENS / 1.33)
    chunks: list[Chunk] = []
    carry = ""  # overlap text from the previous chunk
    parts: list[str] = []  # new content only
    tokens = 0
    page: int | None = None
    sec: str | None = None

    def emit() -> None:
        nonlocal carry, parts, tokens, page, sec
        body = "\n".join(parts)
        text = f"{carry}\n{body}" if carry else body
        chunks.append(Chunk(len(chunks), text, page, sec, approx_tokens(text)))
        carry = " ".join(body.split()[-overlap_words:])
        parts, tokens, page, sec = [], 0, None, None

    for u_page, u_sec, u_text in units:
        t = approx_tokens(u_text)
        carry_tokens = approx_tokens(carry) if carry else 0
        if parts and carry_tokens + tokens + t > MAX_TOKENS:
            emit()
            carry_tokens = approx_tokens(carry) if carry else 0
        if not parts:
            page, sec = u_page, u_sec
        parts.append(u_text)
        tokens += t
        if carry_tokens + tokens >= TARGET_TOKENS:
            emit()
    if parts:
        emit()
    return chunks
