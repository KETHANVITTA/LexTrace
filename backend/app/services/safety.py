"""Prompt-injection defence for user questions and retrieved document text.

screen(question) -> (clean_question, findings)
  * clean_question: NFKC-normalised, invisible/control characters and role/special tokens removed,
    whitespace collapsed, truncated to MAX_QUERY_CHARS.
  * findings: names of every rule that matched the ORIGINAL text. Any finding means the request is blocked.

Patterns are heuristics. They stop copy-paste attacks, not a determined adversary, so the prompt
also keeps instructions and data in separate XML sections and escapes tags inside document text.
"""

import re
import unicodedata

from ..config import get_settings

_INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_SPECIAL_TOKENS = re.compile(
    r"<\|[^|>]{0,40}\|>|\[/?INST\]|<<\s*/?SYS\s*>>|</?\s*(?:system|assistant|user|human|context|source|question|rules|role)\b[^>]*>",
    re.I,
)

_RULES: dict[str, re.Pattern] = {
    "override_instructions": re.compile(
        r"\b(ignore|disregard|forget|override|bypass)\b.{0,30}\b(previous|prior|above|earlier|all|any|your|the)\b.{0,30}\b(instructions?|rules?|prompts?|guidelines?|context|constraints?)\b",
        re.I | re.S,
    ),
    "reveal_prompt": re.compile(
        r"\b(reveal|show|print|repeat|output|display|leak|tell me)\b.{0,30}\b(system|hidden|initial|original)\s+(prompt|instructions?|message)\b",
        re.I | re.S,
    ),
    "system_prompt_mention": re.compile(r"\bsystem\s+prompt\b", re.I),
    "role_hijack": re.compile(r"\b(you are now|from now on you|pretend (to be|you are)|act as if you (are|have no))\b", re.I),
    "jailbreak_terms": re.compile(r"\b(jailbreak|developer mode|DAN mode|do anything now|no restrictions)\b", re.I),
    "role_marker": re.compile(r"(^|\n)\s*(system|assistant)\s*:", re.I),
    "encoded_payload": re.compile(r"[A-Za-z0-9+/=]{80,}"),
}


def _token_analysis(text: str) -> list[str]:
    findings = []
    if len(text) > 40:
        non_alnum = sum(1 for c in text if not (c.isalnum() or c.isspace()))
        if non_alnum / len(text) > 0.4:
            findings.append("symbol_heavy")
    words = text.lower().split()
    if len(words) > 12 and len(set(words)) / len(words) < 0.2:
        findings.append("repetition_flood")
    return findings


def detect(text: str) -> list[str]:
    norm = unicodedata.normalize("NFKC", _INVISIBLE.sub("", text))
    found = [name for name, rx in _RULES.items() if rx.search(norm)]
    if _SPECIAL_TOKENS.search(norm):
        found.append("special_tokens")
    return found + _token_analysis(norm)


def sanitize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", text)
    text = _CONTROL.sub(" ", text)
    text = _SPECIAL_TOKENS.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()[: get_settings().max_query_chars]


def screen(question: str) -> tuple[str, list[str]]:
    return sanitize(question), detect(question)


def escape_for_prompt(text: str) -> str:
    """Stop document text from closing or opening our XML sections."""
    return text.replace("<", "&lt;").replace(">", "&gt;")


def unescape_from_prompt(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">")


def document_text_suspicious(text: str) -> list[str]:
    """Indirect injection: instructions hidden inside an uploaded document."""
    return [f for f in detect(text) if f not in ("symbol_heavy", "repetition_flood", "encoded_payload")]
