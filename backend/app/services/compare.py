"""Clause-level comparison of two versions of a contract.

1. Both documents are split into clauses.
2. Clauses are matched one-to-one by similarity of wording (embedding cosine and word overlap) and of their
   titles, so a clause that was renumbered or reworded still pairs with its counterpart.
3. Each pair is unchanged or modified (with a word-level diff for highlighting). Unpaired clauses are added or removed.
4. Changed numbers, periods and amounts are pulled out as key changes, and clauses that touch risky topics are marked high impact.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from . import risk
from .clauses import Clause
from .embeddings import get_embedder
from .text_utils import normalize, tokens

MATCH_THRESHOLD = 0.45
_NUMWORDS = {
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "twelve",
    "fifteen",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "ninety",
    "hundred",
    "thousand",
    "million",
    "net",
}
_NUMERIC = re.compile(r"\d")


@dataclass
class Row:
    status: str  # unchanged | modified | added | removed
    label: str
    number_a: str | None = None
    number_b: str | None = None
    text_a: str = ""
    text_b: str = ""
    page_a: int | None = None
    page_b: int | None = None
    similarity: float | None = None
    segments_a: list[dict] = field(default_factory=list)
    segments_b: list[dict] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)  # changed numbers, periods and amounts
    edits: list[str] = field(default_factory=list)  # other wording changes, shortened
    impact: str = "normal"  # "high" when the clause touches a risky topic

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _is_numeric(tok: str) -> bool:
    return bool(_NUMERIC.search(tok)) or tok.lower().strip("()-,.") in _NUMWORDS


def word_diff(a: str, b: str) -> tuple[list[dict], list[dict], list[str], list[str]]:
    """Word-level diff. Returns highlight segments for each side and 'old -> new' strings for changed numbers."""
    wa, wb = a.split(), b.split()
    sm = SequenceMatcher(None, [w.lower() for w in wa], [w.lower() for w in wb], autojunk=False)
    seg_a: list[dict] = []
    seg_b: list[dict] = []
    changes: list[str] = []
    edits: list[str] = []
    short = lambda t: t if len(t) <= 60 else t[:57] + "..."  # noqa: E731
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        ta, tb = " ".join(wa[i1:i2]), " ".join(wb[j1:j2])
        if op == "equal":
            seg_a.append({"text": ta, "changed": False})
            seg_b.append({"text": tb, "changed": False})
            continue
        if ta:
            seg_a.append({"text": ta, "changed": True})
        if tb:
            seg_b.append({"text": tb, "changed": True})
        if op == "replace" and (any(_is_numeric(w) for w in wa[i1:i2]) or any(_is_numeric(w) for w in wb[j1:j2])):
            # include a little context so "30 -> 45" reads as "30 days -> 45 days"
            tail_a = wa[i2 : i2 + 1] if i2 < len(wa) and not _is_numeric(wa[i2]) else []
            tail_b = wb[j2 : j2 + 1] if j2 < len(wb) and not _is_numeric(wb[j2]) else []
            changes.append(f"{' '.join(wa[i1:i2] + tail_a)} \u2192 {' '.join(wb[j1:j2] + tail_b)}")
        elif op == "delete" and any(_is_numeric(w) for w in wa[i1:i2]):
            changes.append(f"removed: {ta}")
        elif op == "insert" and any(_is_numeric(w) for w in wb[j1:j2]):
            changes.append(f"added: {tb}")
        elif op == "replace":
            edits.append(f"\u201c{short(ta)}\u201d \u2192 \u201c{short(tb)}\u201d")
        elif op == "delete":
            edits.append(f"removed \u201c{short(ta)}\u201d")
        elif op == "insert":
            edits.append(f"added \u201c{short(tb)}\u201d")
    # merge adjacent segments with the same flag so the UI renders fewer spans
    for seg in (seg_a, seg_b):
        i = 0
        while i < len(seg) - 1:
            if seg[i]["changed"] == seg[i + 1]["changed"]:
                seg[i]["text"] += " " + seg[i + 1]["text"]
                del seg[i + 1]
            else:
                i += 1
    return seg_a, seg_b, changes, edits


def _similarity_matrix(a: list[Clause], b: list[Clause]) -> list[list[float]]:
    emb = get_embedder()
    ea, eb = emb.embed([c.text for c in a]), emb.embed([c.text for c in b])
    cos = ea @ eb.T
    ta = [set(tokens(c.text)) for c in a]
    tb = [set(tokens(c.text)) for c in b]
    out = []
    for i, ca in enumerate(a):
        row = []
        for j, cb in enumerate(b):
            union = ta[i] | tb[j]
            jac = len(ta[i] & tb[j]) / len(union) if union else 0.0
            title = SequenceMatcher(None, normalize(ca.label), normalize(cb.label)).ratio()
            same_num = 0.1 if ca.number and ca.number == cb.number else 0.0
            row.append(0.65 * max(float(cos[i, j]), jac) + 0.25 * title + same_num)
        out.append(row)
    return out


def compare_clauses(a: list[Clause], b: list[Clause]) -> list[Row]:
    sims = _similarity_matrix(a, b) if a and b else []
    pairs = sorted(((sims[i][j], i, j) for i in range(len(a)) for j in range(len(b)) if sims[i][j] >= MATCH_THRESHOLD), reverse=True)
    a2b: dict[int, int] = {}
    b2a: dict[int, int] = {}
    for _s, i, j in pairs:
        if i not in a2b and j not in b2a:
            a2b[i], b2a[j] = j, i

    def pair_row(i: int, j: int) -> Row:
        ca, cb = a[i], b[j]
        if normalize(ca.text) == normalize(cb.text):
            return Row("unchanged", cb.label, ca.number, cb.number, ca.text, cb.text, ca.page, cb.page, 1.0)
        sa, sb, ch, ed = word_diff(ca.text, cb.text)
        sev = "high" if risk.scan_text(ca.text) or risk.scan_text(cb.text) else "normal"
        return Row(
            "modified", cb.label, ca.number, cb.number, ca.text, cb.text, ca.page, cb.page, round(sims[i][j], 3), sa, sb, ch, ed, sev
        )

    def removed_row(i: int) -> Row:
        c = a[i]
        return Row(
            "removed",
            c.label,
            c.number,
            None,
            c.text,
            "",
            c.page,
            None,
            None,
            [{"text": c.text, "changed": True}],
            [],
            [],
            [],
            impact="high" if risk.scan_text(c.text) else "normal",
        )

    rows: list[Row] = []
    emitted: set[int] = set()
    for j, cb in enumerate(b):
        if j in b2a:
            for i in range(b2a[j]):  # removed clauses that sat before this one in the base version
                if i not in a2b and i not in emitted:
                    rows.append(removed_row(i))
                    emitted.add(i)
            rows.append(pair_row(b2a[j], j))
        else:
            rows.append(
                Row(
                    "added",
                    cb.label,
                    None,
                    cb.number,
                    "",
                    cb.text,
                    None,
                    cb.page,
                    None,
                    [],
                    [{"text": cb.text, "changed": True}],
                    [],
                    [],
                    impact="high" if risk.scan_text(cb.text) else "normal",
                )
            )
    rows += [removed_row(i) for i in range(len(a)) if i not in a2b and i not in emitted]
    return rows


def key_changes(rows: list[Row]) -> list[str]:
    """Plain-language list built from the diff alone (no LLM, so every statement is traceable)."""
    out = []
    for r in rows:
        num = r.number_b or r.number_a
        name = f"{num}. {r.label}" if num else r.label
        if r.status == "modified":
            detail = r.changes[:3] or r.edits[:2]
            out.append(f"{name}: " + ("; ".join(detail) if detail else "wording changed"))
        elif r.status == "added":
            out.append(f"{name}: new clause added")
        elif r.status == "removed":
            out.append(f"{name}: clause removed")
    return out


def counts(rows: list[Row]) -> dict:
    c = {"unchanged": 0, "modified": 0, "added": 0, "removed": 0}
    for r in rows:
        c[r.status] += 1
    return c
