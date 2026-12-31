"""Find and replace secrets and personal identifiers before anything is stored.

Every match is a span the owner can accept, undo, or add to. Precision over recall: a
10-digit parameter count must not be mistaken for a phone number.
"""

from __future__ import annotations

import math
import re
from collections import Counter

LABELS = {
    "api_key": "[redacted API key]",
    "secret": "[redacted secret]",
    "email": "[redacted email]",
    "phone": "[redacted phone]",
    "url_token": "[redacted credential]",
    "card": "[redacted card number]",
    "custom": "[redacted]",
}

# Provider prefixes. `group` 0 is the whole match.
_TOKENS = [
    r"(?<![A-Za-z0-9])sk-ant-[A-Za-z0-9_-]{16,}",
    r"(?<![A-Za-z0-9])sk-(?:proj-|svcacct-|admin-|or-v1-)?[A-Za-z0-9_-]{16,}",
    r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{16,}",
    r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{20,}",
    r"(?<![A-Za-z0-9])xox[abeoprs]-[A-Za-z0-9-]{10,}",
    r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Z])",
    r"(?<![A-Za-z0-9])fw_[A-Za-z0-9]{16,}",
    r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{30,}",
    r"(?<![A-Za-z0-9])hf_[A-Za-z0-9]{20,}",
    r"(?<![A-Za-z0-9])r8_[A-Za-z0-9]{20,}",
    r"(?<![A-Za-z0-9])gsk_[A-Za-z0-9]{20,}",
    r"(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}",
]
_PRIVATE_KEY = r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"

_KEYWORD = (
    r"(?<![A-Za-z])(?:api[_ -]?key|secret(?:[_-]?access)?[_-]?key|client[_-]?secret|access[_-]?key|"
    r"access[_-]?token|auth[_-]?token|secret|token|key|bearer|authorization)(?![A-Za-z])"
)
_KEYED = re.compile(
    _KEYWORD + r"[\"']?\s*(?:is|=|:)?\s*(?:Bearer\s+)?[\"']?(?P<value>[A-Za-z0-9_\-+/=.~]{12,})",
    re.IGNORECASE,
)
_BEARER = re.compile(r"(?<![A-Za-z])Bearer\s+(?P<value>[A-Za-z0-9._~+/-]{16,}=*)")
_PASSWORD = re.compile(
    r"(?<![A-Za-z])(?:password|passwd|pwd)(?![A-Za-z])[\"']?\s*(?:is|=|:)\s*[\"']?(?P<value>[^\s\"',;]{6,})",
    re.IGNORECASE,
)
_URL_USERINFO = re.compile(r"[a-z][a-z0-9+.-]*://(?P<value>[^\s/:@\"']*:[^\s/@\"']+)@", re.IGNORECASE)
_URL_PARAM = re.compile(
    r"[?&](?:token|key|api_key|apikey|access_token|auth|sig|signature|secret|password)="
    r"(?P<value>[^&\s\"'#)\]]{6,})",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}")
_PHONES = [
    # +country code, then grouped or plain digits
    re.compile(r"(?<![\w.+])\+\d{1,3}[ -]?(?:\(\d{1,5}\)[ -]?)?\d{2,5}(?:[ -]?\d{2,5}){1,3}(?![\w.]*\d)"),
    # (555) 123-4567 and 555-123-4567
    re.compile(r"(?<![\w.-])(?:\(\d{3}\)\s?|\d{3}-)\d{3}-\d{4}(?![\w-])"),
    # Indian mobile written as two groups of five
    re.compile(r"(?<![\w.,-])[6-9]\d{4}[ -]\d{5}(?![\w.,%-]*\d)"),
]
_PHONE_CONTEXT = re.compile(
    r"(?<![A-Za-z])(?:phone|mobile|whats ?app|call me|contact|number|tel)(?:\s+(?:number|no|is|on|at))*"
    r"\W{0,4}(?P<value>(?<!\d)\d{10}(?!\d))",
    re.IGNORECASE,
)
_CARD = re.compile(r"(?<![\w.])(?:\d[ -]?){12,18}\d(?![\w.]*\d)")


def _entropy(value: str) -> float:
    counts = Counter(value)
    return -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())


def _looks_secret(value: str) -> bool:
    """A random-looking token: letters and digits mixed with high character entropy."""
    core = value.strip(".=-_/")
    if len(core) < 12 or not re.search(r"\d", core) or not re.search(r"[A-Za-z]", core):
        return False
    return _entropy(core) >= 3.2


def _luhn(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        number = int(char)
        if position % 2:
            number = number * 2 - 9 if number > 4 else number * 2
        total += number
    return total % 10 == 0


def _raw_spans(text: str):
    for match in re.finditer(_PRIVATE_KEY, text):
        yield "secret", match.start(), match.end()
    for pattern in _TOKENS:
        for match in re.finditer(pattern, text):
            yield "api_key", match.start(), match.end()
    for match in _URL_USERINFO.finditer(text):
        yield "url_token", match.start("value"), match.end("value")
    for match in _URL_PARAM.finditer(text):
        yield "url_token", match.start("value"), match.end("value")
    for match in _PASSWORD.finditer(text):
        yield "secret", match.start("value"), match.end("value")
    for pattern in (_BEARER, _KEYED):
        for match in pattern.finditer(text):
            if _looks_secret(match["value"]):
                yield "secret", match.start("value"), match.start("value") + len(match["value"].rstrip("."))
    for match in _EMAIL.finditer(text):
        yield "email", match.start(), match.end()
    for match in _CARD.finditer(text):
        digits = re.sub(r"\D", "", match[0])
        if 13 <= len(digits) <= 19 and digits[0] in "3456" and _luhn(digits):
            yield "card", match.start(), match.end()
    for pattern in _PHONES:
        for match in pattern.finditer(text):
            if 8 <= len(re.sub(r"\D", "", match[0])) <= 15:
                yield "phone", match.start(), match.end()
    for match in _PHONE_CONTEXT.finditer(text):
        yield "phone", match.start("value"), match.end("value")


def find(text: str) -> list[dict]:
    """Non-overlapping spans in order. Where two rules overlap, the first listed wins."""
    taken: list[tuple[int, int, str]] = []
    for kind, start, end in _raw_spans(text or ""):
        if end > start and all(end <= s or start >= e for s, e, _ in taken):
            taken.append((start, end, kind))
    return [
        {"start": start, "end": end, "kind": kind, "replacement": LABELS[kind]}
        for start, end, kind in sorted(taken)
    ]


def apply(text: str, spans: list[dict]) -> str:
    """Replace spans (merging overlaps, ignoring anything out of range)."""
    out, cursor = [], 0
    for span in sorted(spans, key=lambda s: (s["start"], -s["end"])):
        start, end = max(0, span["start"]), min(len(text), span["end"])
        if end <= start or end <= cursor:
            continue
        if start >= cursor:
            out.append(text[cursor:start])
            out.append(span.get("replacement") or LABELS["custom"])
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


def redact(text: str) -> str:
    return apply(text, find(text))
