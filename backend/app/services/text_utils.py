import re
import unicodedata

_WORD = re.compile(r"[a-z0-9]+")

# Question words and generic contract words carry no retrieval signal.
STOPWORDS = frozenset(
    """
a an the of to and or in on for is are was were be been by with as at this that these those it its from
what when where which who whom how why does do did can could would should will shall may might any
about say says said state states mention mentions much many there their they them his her has have had
contract agreement document documents party parties
long last lasts apply applies tell explain describe summarize please list include includes
""".split()
)

_SUFFIXES = ("ization", "ations", "ments", "ment", "ities", "ity", "ings", "ing", "ion", "ies", "ied", "ed", "es", "s", "e")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"\s+", " ", text).strip()


def stem(word: str) -> str:
    for _ in range(2):  # two passes: "payments" -> "payment" -> "pay"
        for suf in _SUFFIXES:
            if word.endswith(suf) and len(word) - len(suf) >= 3:
                word = word[: -len(suf)] + ("y" if suf in ("ies", "ied") else "")
                break
        else:
            break
    return word


def tokens(text: str, drop_stop: bool = True) -> list[str]:
    words = _WORD.findall(normalize(text))
    if drop_stop:
        words = [w for w in words if w not in STOPWORDS]
    return [stem(w) for w in words]


def sentences(text: str) -> list[str]:
    """Split on sentence punctuation followed by whitespace, without breaking '1.5%' or '(30)'."""
    parts = re.split(r"(?<=[.!?])[\"')\]]*\s+(?=[A-Z\"'(\[\d])|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]
