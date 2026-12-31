"""RSS 2.0 and Atom. Used for lab blogs, researcher blogs and YouTube channel feeds."""

from datetime import timedelta
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from server import clock
from server.intel.adapters import Batch, Context, Item, SourceError
from server.intel.textutil import clean
from server.intel.urls import safe_canonical

ATOM = "{http://www.w3.org/2005/Atom}"
DC = "{http://purl.org/dc/elements/1.1/}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}"
MEDIA = "{http://search.yahoo.com/mrss/}"


def entries(body: bytes) -> list[dict]:
    """Every entry of an RSS or Atom document as plain dicts. Raises SourceError."""
    try:
        root = ElementTree.fromstring(body, forbid_dtd=True)
    except (ParseError, DefusedXmlException, ValueError):
        raise SourceError("The feed could not be parsed.", "format", retryable=False) from None
    out = []
    channel = root.find("channel")
    if channel is not None:
        for row in channel.findall("item"):
            out.append(
                {
                    "title": row.findtext("title"),
                    "link": row.findtext("link"),
                    "id": row.findtext("guid") or row.findtext("link"),
                    "summary": row.findtext("description") or row.findtext(CONTENT + "encoded"),
                    "author": row.findtext(DC + "creator") or row.findtext("author"),
                    "published": row.findtext("pubDate") or row.findtext(DC + "date"),
                    "categories": [c.text or "" for c in row.findall("category")],
                }
            )
        return out
    if root.tag == ATOM + "feed":
        for row in root.findall(ATOM + "entry"):
            links = row.findall(ATOM + "link")
            link = next(
                (n.get("href") for n in links if n.get("rel") in (None, "alternate")),
                links[0].get("href") if links else None,
            )
            summary = row.findtext(ATOM + "summary") or row.findtext(ATOM + "content")
            if not summary:
                summary = row.findtext(f"{MEDIA}group/{MEDIA}description")
            out.append(
                {
                    "title": row.findtext(ATOM + "title"),
                    "link": link,
                    "id": row.findtext(ATOM + "id") or link,
                    "summary": summary,
                    "author": row.findtext(f"{ATOM}author/{ATOM}name"),
                    "published": row.findtext(ATOM + "published") or row.findtext(ATOM + "updated"),
                    "categories": [c.get("term") or "" for c in row.findall(ATOM + "category")],
                }
            )
        return out
    raise SourceError("The feed is neither RSS nor Atom.", "format", retryable=False)


def parse_feed(
    body: bytes, *, now, platform: str, item_type: str, max_age_days: int = 45, limit: int = 40
) -> list[Item]:
    items = []
    oldest = now - timedelta(days=max_age_days)
    for row in entries(body):
        url = safe_canonical((row["link"] or "").strip())
        title = clean(row["title"], 300)
        if not url or not title:
            continue
        published = clock.parse(row["published"])
        if published and published < oldest:
            continue
        items.append(
            Item(
                native_id=clean(row["id"], 500) or url,
                url=url,
                title=title,
                summary=clean(row["summary"], 800) or None,
                author=clean(row["author"], 200) or None,
                published_at=clock.iso(published) if published else None,
                platform=platform,
                item_type=item_type,
                raw={"categories": [clean(c, 60) for c in row["categories"][:8]]},
            )
        )
    # Newest first; undated entries keep feed order at the end.
    items.sort(key=lambda item: item.published_at or "", reverse=True)
    return items[:limit]


def fetch(ctx: Context) -> Batch:
    result = ctx.get(ctx.source["url"], max_bytes=8_000_000, timeout=20)
    return Batch(
        items=parse_feed(
            result.content,
            now=ctx.now,
            platform=ctx.source["platform"],
            item_type=ctx.config.get("item_type", "announcement"),
            max_age_days=ctx.config.get("max_age_days", 45),
            limit=ctx.config.get("limit", 40),
        )
    )
