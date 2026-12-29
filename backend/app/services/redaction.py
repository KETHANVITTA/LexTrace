"""Role-based redaction of money amounts and personal identifiers."""

import re

_AMOUNT = re.compile(
    r"(?:(?:US\$|USD|EUR|GBP|INR|Rs\.?|[$€£₹])\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion|thousand|[kKmM]))?"
    r"|\b\d[\d,]*(?:\.\d+)?\s?(?:dollars|euros|pounds|rupees|USD|EUR|GBP|INR)\b)",
    re.I,
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}\b")


def redact_pii(text: str) -> str:
    text = _EMAIL.sub("[email redacted]", text)
    text = _SSN.sub("[ID redacted]", text)
    return _PHONE.sub("[phone redacted]", text)


def redact_text(text: str, names: list[str] | None = None) -> str:
    text = _AMOUNT.sub("[amount redacted]", redact_pii(text))
    for n in sorted({n for n in (names or []) if n and len(n) > 2}, key=len, reverse=True):
        text = re.sub(re.escape(n), "[party redacted]", text, flags=re.I)
    return text
