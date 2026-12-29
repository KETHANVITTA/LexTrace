"""Rule-based flags for clauses that commonly need a lawyer's attention. Deterministic, so they
work with no LLM and can be audited. Rules are heuristics: a flag means "look here", not "this is bad"."""

import re
from dataclasses import dataclass

from .clauses import Clause


@dataclass(frozen=True)
class Rule:
    key: str
    severity: str  # high | medium | low
    title: str
    pattern: re.Pattern


def _r(key, sev, title, rx):
    return Rule(key, sev, title, re.compile(rx, re.I | re.S))


RULES = [
    _r(
        "unlimited_liability",
        "high",
        "Unlimited liability",
        r"unlimited liability|liabilit(?:y|ies)\b.{0,60}\b(?:is|are|shall be|will be)\s+unlimited|liability (?:shall |will )?(?:not be|is not|be) (?:limited|capped)|without (?:any )?(?:limit|limitation|cap)|no (?:cap|limit) on (?:its |their )?liabilit",
    ),
    _r("uncapped_indemnity", "high", "Broad indemnification", r"indemnif\w+.{0,200}(?:any and all|all) (?:claims|losses|damages|liabilit)"),
    _r("liquidated_damages", "medium", "Liquidated damages or penalties", r"liquidated damages|penalt(?:y|ies)\b"),
    _r("auto_renewal", "medium", "Automatic renewal", r"automatic(?:ally)? renew|auto-?renew|evergreen"),
    _r(
        "termination_convenience",
        "medium",
        "Termination without cause",
        r"terminate\b.{0,80}(?:for convenience|without cause|at any time|for any reason)",
    ),
    _r(
        "unilateral_change",
        "medium",
        "One-sided right to change terms",
        r"(?:may|reserves? the right to) (?:modify|amend|change|revise).{0,80}(?:at any time|sole discretion|without (?:prior )?notice)",
    ),
    _r(
        "non_compete",
        "medium",
        "Non-compete or exclusivity",
        r"non-?compet\w+|shall not (?:directly or indirectly )?(?:engage|compete)|exclusive(?:ly)? (?:right|supplier|provider|dealing)|sole and exclusive",
    ),
    _r(
        "ip_assignment",
        "medium",
        "Assignment of intellectual property",
        r"(?:assigns?|transfers?) (?:to \w+ )?.{0,60}(?:intellectual property|all right, title)|work(?:s)? made for hire",
    ),
    _r("arbitration_waiver", "low", "Mandatory arbitration or jury waiver", r"binding arbitration|waive\w*.{0,30}(?:jury|class action)"),
    _r("sole_discretion", "low", "Sole discretion", r"sole (?:and absolute )?discretion"),
    _r(
        "perpetual_term",
        "low",
        "Perpetual or indefinite obligation",
        r"in perpetuity|perpetual(?:ly)?\b|survive[s]? (?:indefinitely|in perpetuity)",
    ),
]
ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class RiskFlag:
    rule: str
    severity: str
    title: str
    clause: str
    page: int | None
    excerpt: str

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def scan_text(text: str) -> list[Rule]:
    return [r for r in RULES if r.pattern.search(text)]


def scan_clauses(clauses: list[Clause]) -> list[RiskFlag]:
    flags: list[RiskFlag] = []
    for c in clauses:
        for rule in scan_text(c.text):
            m = rule.pattern.search(c.text)
            lo = max(0, m.start() - 60)
            excerpt = re.sub(r"\s+", " ", c.text[lo : m.end() + 100]).strip()
            flags.append(RiskFlag(rule.key, rule.severity, rule.title, f"{c.number + '. ' if c.number else ''}{c.label}", c.page, excerpt))
    return sorted(flags, key=lambda f: (ORDER[f.severity], f.page or 0))
