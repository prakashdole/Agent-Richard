"""Canonical public https links: trackers stripped, private parameters and Instagram refused."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING = {
    "fbclid",
    "gclid",
    "ref",
    "ref_src",
    "ref_url",
    "mc_cid",
    "mc_eid",
    "_hsenc",
    "_hsmi",
    "igshid",
    "si",
}
PRIVATE_PARAM = re.compile(
    "token|signature|password|api.?key|secret|authorization|session|credential", re.IGNORECASE
)
EXCLUDED = re.compile(r"(^|\.)(instagram\.com|instagr\.am|ig\.me)$")
ARXIV_ID = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf|html)/|arxiv:\s*|huggingface\.co/papers/)(\d{4}\.\d{4,5})", re.IGNORECASE
)


def canonical(raw: str, *, upgrade_http: bool = False) -> str:
    """Return the canonical https URL or raise ValueError with a plain reason."""
    if not isinstance(raw, str) or len(raw) > 2048 or re.search(r"[\s\\\x00-\x1f]", raw):
        raise ValueError("Use a public https link.")
    if upgrade_http and raw.lower().startswith("http://"):
        raw = "https://" + raw[7:]
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").lower().rstrip(".")
        netloc_ok = parts.netloc.lower().rstrip(".") in (host, f"{host}:443")
    except ValueError:
        raise ValueError("Use a public https link.") from None
    if EXCLUDED.search(host):
        raise ValueError("Instagram links are excluded from Richard.")
    if (
        parts.scheme != "https"
        or not netloc_ok
        or not re.fullmatch(r"[a-z0-9.-]+\.[a-z][a-z0-9-]+", host)
        or host.endswith((".local", ".internal", ".localhost"))
    ):
        raise ValueError("Use a public https link without credentials.")
    params = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key.lower().startswith("utm_") or key.lower() in TRACKING:
            continue
        if PRIVATE_PARAM.search(key):
            raise ValueError("Remove private parameters before saving the link.")
        params.append((key, value))
    path = parts.path
    if host in ("www.arxiv.org", "arxiv.org", "export.arxiv.org"):
        host = "arxiv.org"
        path = re.sub(r"^/(?:pdf|html)/(.+?)(?:\.pdf)?$", r"/abs/\1", path)
        path = re.sub(r"^(/abs/\d{4}\.\d{4,5})v\d+$", r"\1", path)
    if host in ("www.github.com", "www.huggingface.co"):
        host = host[4:]
    return urlunsplit(("https", host, path.rstrip("/") or "/", urlencode(sorted(params)), ""))


def safe_canonical(raw: str | None, *, upgrade_http: bool = True) -> str | None:
    try:
        return canonical(raw or "", upgrade_http=upgrade_http)
    except ValueError:
        return None


def arxiv_id(text: str | None) -> str | None:
    match = ARXIV_ID.search(text or "")
    return match[1] if match else None


def publisher(url: str) -> str:
    """Who published a link: the org for code and model hosts, otherwise the site."""
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    segments = [s for s in parts.path.split("/") if s]
    if host in ("github.com", "huggingface.co") and segments:
        owner = (
            segments[1]
            if segments[0] in ("blog", "spaces", "datasets") and len(segments) > 2
            else segments[0]
        )
        return f"{host}/{owner.lower()}"
    return host
