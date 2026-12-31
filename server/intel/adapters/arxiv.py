"""arXiv daily RSS for the AI categories (one request a day is enough; ToU: 1 request / 3 s)."""

import re

from server import clock
from server.intel.adapters import Batch, Context, Item
from server.intel.adapters.feeds import entries
from server.intel.textutil import clean
from server.intel.urls import arxiv_id, safe_canonical

ANNOUNCE = re.compile(r"Announce Type:\s*([\w-]+)")


def parse_arxiv(body: bytes) -> list[Item]:
    items = []
    for row in entries(body):
        url = safe_canonical((row["link"] or "").strip())
        identifier = arxiv_id(url)
        title = clean(row["title"], 300)
        if not url or not identifier or not title:
            continue
        description = row["summary"] or ""
        announce = ANNOUNCE.search(description)
        if announce and announce[1].startswith("replace"):
            continue
        abstract = description.split("Abstract:", 1)[-1]
        published = clock.parse(row["published"])
        authors = [a.strip() for a in clean(row["author"], 2000).split(",") if a.strip()]
        items.append(
            Item(
                native_id=identifier,
                url=url,
                title=title,
                summary=clean(abstract, 2400) or None,
                author=", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "") or None,
                published_at=clock.iso(published) if published else None,
                platform="arxiv",
                item_type="paper",
                raw={"authors": authors[:40], "categories": [c for c in row["categories"][:6] if c]},
            )
        )
    return items


def fetch(ctx: Context) -> Batch:
    result = ctx.get(ctx.source["url"], max_bytes=12_000_000, timeout=30)
    return Batch(items=parse_arxiv(result.content))
