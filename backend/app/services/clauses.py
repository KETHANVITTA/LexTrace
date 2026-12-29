"""Split a document into clauses (numbered sections, articles or headings)."""

import re
from dataclasses import dataclass

from .chunking import looks_like_header
from .extract import Block

_NUMBERED = re.compile(r"^(?P<num>\d+(?:\.\d+)*)[.)]?\s+(?P<rest>\S.*)$", re.S)
_ARTICLE = re.compile(r"^(?:ARTICLE|SECTION)\s+(?P<num>[IVXLC\d]+)\b[.:\- ]*(?P<rest>.*)$", re.I | re.S)


@dataclass
class Clause:
    index: int
    number: str | None
    label: str  # short human name, e.g. "Payment Terms"
    text: str
    page: int | None


def _label(text: str, n: int = 6) -> str:
    words = re.sub(r"^(?:\d+(?:\.\d+)*[.)]?\s*|(?:ARTICLE|SECTION)\s+[IVXLC\d]+[.:\- ]*)", "", text, flags=re.I).split()
    return " ".join(words[:n]).strip(" .:;,-") or "Untitled"


def _starts_clause(b: Block) -> tuple[bool, str | None]:
    t = b.text.strip()
    m = _NUMBERED.match(t) or _ARTICLE.match(t)
    if m and (m.groupdict().get("num")):
        return True, m.group("num")
    if b.is_heading or looks_like_header(t):
        return True, None
    return False, None


def split_clauses(blocks: list[Block]) -> list[Clause]:
    clauses: list[Clause] = []
    cur_text: list[str] = []
    cur_meta: dict = {}

    def flush():
        if cur_text:
            text = "\n".join(cur_text).strip()
            clauses.append(Clause(len(clauses), cur_meta.get("num"), _label(cur_text[0]), text, cur_meta.get("page")))

    for b in blocks:
        if not b.text.strip():
            continue
        starts, num = _starts_clause(b)
        if starts:
            flush()
            cur_text, cur_meta = [b.text.strip()], {"num": num, "page": b.page}
        else:
            if not cur_text:
                cur_meta = {"num": None, "page": b.page}
            cur_text.append(b.text.strip())
    flush()
    return clauses
