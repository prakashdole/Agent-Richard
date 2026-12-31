"""Small deterministic text helpers. Feed text is data: it is cleaned and never followed."""

import hashlib
import html
import re

# Words ignored when comparing titles.
STOP = frozenset(
    re.findall(
        r"\S+",
        "a an and are as at be by for from how in into is it its of on or our the their this to via we with "
        "you your new now using use can will more than that these those what why when where which who not no "
        "yes all any introducing announcing release released launches launch update updates model models ai "
        "llm llms",
    )
)


def clean(value: str | None, limit: int = 600) -> str:
    """Strip markup and collapse whitespace."""
    if not value:
        return ""
    text = str(value)[: limit * 8]
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = html.unescape(re.sub(r"<[^>]*>", " ", html.unescape(text)))
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "…"


def sentences(text: str | None) -> list[str]:
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"(])", " ".join(text.split()))
    return [p.strip() for p in parts if len(p.strip()) > 12]


def first_sentence(text: str | None, limit: int = 300) -> str | None:
    found = sentences(text)
    value = found[0] if found else (text or "").strip()
    return clean(value, limit) or None


def title_tokens(title: str) -> frozenset[str]:
    words = re.findall(r"[a-z0-9][a-z0-9.+-]*", title.lower())
    kept = (w.strip(".-") for w in words if w not in STOP)
    # One-character words are noise, except digits: "Qwen 4" and "Qwen 5" are different things.
    return frozenset(w for w in kept if len(w) > 1 or w.isdigit())


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def content_hash(*parts: str | None) -> str:
    return hashlib.sha256("\x1f".join(p or "" for p in parts).encode()).hexdigest()


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:80]


def word_pattern(names: list[str]) -> re.Pattern:
    """One case-insensitive, word-bounded pattern for a list of names (longest first)."""
    ordered = sorted({n for n in names if n}, key=len, reverse=True)
    if not ordered:
        return re.compile(r"(?!x)x")
    return re.compile(
        r"(?<![\w-])(?:" + "|".join(re.escape(n) for n in ordered) + r")(?![\w-])", re.IGNORECASE
    )
