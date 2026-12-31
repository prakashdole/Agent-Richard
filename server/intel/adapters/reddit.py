"""Reddit through the official OAuth API only.

Reddit ended RSS on 13 November 2026 and closes public Data API access in March 2027, so this
works only for an owner who already has an approved app. Otherwise: "not configured".
"""

from datetime import UTC, datetime

from server import clock, config
from server.intel.adapters import Batch, Context, Item, SourceError, require_json
from server.intel.textutil import clean
from server.intel.urls import safe_canonical

SETTINGS = ("RICHARD_REDDIT_CLIENT_ID", "RICHARD_REDDIT_CLIENT_SECRET", "RICHARD_REDDIT_USER_AGENT")


def configured() -> bool:
    return all(config.env(name) for name in SETTINGS)


def parse_listing(payload: dict) -> list[Item]:
    items = []
    for child in (payload.get("data") or {}).get("children") or []:
        row = child.get("data") or {}
        if row.get("over_18") or row.get("removed_by_category") or row.get("stickied"):
            continue
        permalink = row.get("permalink", "")
        title = clean(row.get("title"), 300)
        if not permalink.startswith("/r/") or not title or not row.get("id"):
            continue
        try:
            published = clock.iso(datetime.fromtimestamp(float(row["created_utc"]), UTC))
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            published = None
        items.append(
            Item(
                native_id=str(row["id"]),
                url=f"https://www.reddit.com{permalink.rstrip('/')}",
                title=title,
                summary=clean(row.get("selftext"), 600) or None,
                author=clean(row.get("author"), 80) or None,
                published_at=published,
                platform="reddit",
                item_type="post",
                engagement={"reddit_score": row.get("score"), "comments": row.get("num_comments")},
                raw={
                    "target": safe_canonical(row.get("url_overridden_by_dest")),
                    "subreddit": row.get("subreddit"),
                },
            )
        )
    return items


def fetch(ctx: Context) -> Batch:
    if not configured():
        raise SourceError("Reddit is not configured.", "not_configured", retryable=False)
    client_id, client_key, agent = (config.env(name) for name in SETTINGS)
    # Application-only OAuth grant, as Reddit documents it for server apps.
    grant = require_json(
        ctx.get(
            "https://www.reddit.com/api/v1/access_token",
            method="POST",
            data={"grant_type": "client_credentials"},
            auth=(client_id, client_key),
            headers={"User-Agent": agent},
        )
    )
    bearer = grant.get("access_token")
    if not bearer:
        raise SourceError(
            "Reddit did not accept the app credentials. Check them in .env.", "refused", retryable=False
        )
    subs = "+".join(ctx.config.get("subreddits", ["LocalLLaMA", "MachineLearning"]))
    result = ctx.get(
        f"https://oauth.reddit.com/r/{subs}/top?t=day&limit=50&raw_json=1",
        headers={"Authorization": f"Bearer {bearer}", "User-Agent": agent},
        max_bytes=4_000_000,
    )
    return Batch(items=parse_listing(require_json(result)))
