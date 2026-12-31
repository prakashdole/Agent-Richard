"""X through the official API v2 recent search only.

X bills every post it returns, so each call is reserved and settled through `ctx.meter`
(server.providers.x_billing). The newest post id of each query is sent back as `since_id`,
so a refresh pays only for new posts. Nothing is retried: the next scheduled refresh tries again.
"""

import hashlib
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from server import clock, config
from server.intel import x_accounts
from server.intel.adapters import Batch, Context, Item, SourceError, require_json
from server.intel.textutil import clean
from server.providers import x_billing

SEARCH = "https://api.x.com/2/tweets/search/recent"
# Recent search covers 7 days and refuses an older since_id, so stop sending it a little earlier.
SINCE_MAX_AGE = timedelta(days=6, hours=12)
SNOWFLAKE_EPOCH_MS = 1288834974657
# X answered with an error and no posts, so there is nothing to bill.
NOT_CHARGED = {"rate_limited", "refused", "http_error"}
NEVER_SENT = {"offline", "blocked", "dns"}


def configured() -> bool:
    return x_billing.setup().configured


def cursor_key(query: str) -> str:
    return "x_since:" + hashlib.sha256(query.encode()).hexdigest()[:16]


def usable_since(post_id: str | None, now: datetime) -> str | None:
    """The id, when X will still accept it. Post ids carry their creation time."""
    if not post_id or not post_id.isdigit():
        return None
    created = datetime.fromtimestamp(((int(post_id) >> 22) + SNOWFLAKE_EPOCH_MS) / 1000, UTC)
    return post_id if now - created < SINCE_MAX_AGE else None


def parse_search(payload: dict) -> list[Item]:
    items = []
    for row in payload.get("data") or []:
        identifier = str(row.get("id", ""))
        text = clean(row.get("text"), 600)
        if not identifier.isdigit() or not text or row.get("withheld"):
            continue
        published = clock.parse(row.get("created_at"))
        metrics = row.get("public_metrics") or {}
        items.append(
            Item(
                native_id=identifier,
                url=f"https://x.com/i/status/{identifier}",
                title=clean(text, 200),
                summary=text,
                published_at=clock.iso(published) if published else None,
                platform="x",
                item_type="post",
                engagement={"x_likes": metrics.get("like_count"), "comments": metrics.get("reply_count")},
            )
        )
    return items


def fetch(ctx: Context) -> Batch:
    if ctx.meter is None:
        raise SourceError("X is not configured.", "not_configured", retryable=False)
    queries = (ctx.x_queries or [x_accounts.TOPIC_QUERY])[: x_accounts.MAX_QUERIES]
    try:
        entries = ctx.meter.reserve(len(queries))
    except x_billing.Refused as refusal:
        code = "budget" if refusal.state == "blocked" else "not_configured"
        raise SourceError(refusal.reason, code, retryable=False) from None
    headers = {"Authorization": f"Bearer {config.env('RICHARD_X_BEARER_TOKEN')}"}
    batch = Batch()
    for number, (query, entry) in enumerate(zip(queries, entries, strict=True)):
        params = {
            "query": query,
            "max_results": x_billing.MAX_RESULTS,
            "tweet.fields": "created_at,public_metrics,withheld",
        }
        since = usable_since((ctx.config.get("since") or {}).get(query), ctx.now)
        if since:
            params["since_id"] = since
        try:
            payload = require_json(ctx.get(f"{SEARCH}?{urlencode(params)}", headers=headers))
        except SourceError as error:
            if error.code in NOT_CHARGED:
                ctx.meter.not_charged(entry)
            elif error.code in NEVER_SENT:
                ctx.meter.release([entry])
            # Anything else may have been billed: the reservation stays as an unknown charge.
            ctx.meter.release(entries[number + 1 :])
            failure = SourceError(error.message, error.code, retryable=False, retry_after=error.retry_after)
            if number == 0:
                raise failure from None
            batch.error = failure  # keep the posts already paid for
            return batch
        ctx.meter.used(entry, len(payload.get("data") or []))
        batch.items += parse_search(payload)
        newest = str((payload.get("meta") or {}).get("newest_id") or "")
        if newest.isdigit():
            batch.cursors[cursor_key(query)] = newest
    return batch
