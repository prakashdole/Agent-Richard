"""Fetch a source, store its items, group them into developments and refresh entities."""

import json
import logging
import re
import sqlite3
from datetime import timedelta
from urllib.parse import urlsplit

from server import clock, net, settings_store, taxonomy, usage
from server.ids import new_id
from server.intel import capability, catalog, developments, group, modelsdb, registry, technologies
from server.intel.adapters import Batch, Item, SourceError, x
from server.intel.adapters import Context as AdapterContext
from server.intel.context import Context
from server.intel.textutil import clean, content_hash
from server.intel.urls import arxiv_id, safe_canonical
from server.providers import x_billing

logger = logging.getLogger(__name__)
PAID = {"x"}
# Concepts that make an arXiv paper worth keeping even when no followed topic matches.
EMERGING = {t[0] for t in registry.TECHNOLOGIES}


def store_items(conn: sqlite3.Connection, source_id: str, items: list[Item]) -> list[tuple[str, bool]]:
    """Insert or update by (source, native id). Returns (item id, is_new) for new or changed rows."""
    out = []
    now = clock.now_iso()
    for item in items:
        # Two Hacker News searches can return the same story; it is stored once.
        if (
            item.platform == "hackernews"
            and conn.execute(
                "SELECT 1 FROM items WHERE platform='hackernews' AND native_id=? AND source_id != ?",
                (item.native_id, source_id),
            ).fetchone()
        ):
            continue
        url = safe_canonical(item.url)
        # A post's identity is the page it links to; that link goes through the same checks.
        canonical = safe_canonical(item.raw.get("target")) or url
        title = clean(item.title, 300)
        if not url or not canonical or not title:
            continue
        digest = content_hash(title, item.summary, canonical)
        row = conn.execute(
            "SELECT id, content_hash, engagement_json FROM items WHERE source_id=? AND native_id=?",
            (source_id, item.native_id),
        ).fetchone()
        engagement = {k: v for k, v in item.engagement.items() if v is not None}
        if row:
            changed = row["content_hash"] != digest or json.loads(row["engagement_json"]) != engagement
            if changed:
                conn.execute(
                    "UPDATE items SET title=?, summary=?, content_hash=?, engagement_json=?, raw_json=?, "
                    "updated_at=? WHERE id=?",
                    (
                        title,
                        item.summary,
                        digest,
                        json.dumps(engagement),
                        json.dumps(item.raw),
                        now,
                        row["id"],
                    ),
                )
                out.append((row["id"], False))
            continue
        item_id = new_id("itm")
        conn.execute(
            "INSERT INTO items(id, source_id, native_id, url, canonical_url, title, author, summary, "
            "content_hash, published_at, fetched_at, platform, item_type, arxiv_id, engagement_json, raw_json) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                item_id,
                source_id,
                item.native_id,
                url,
                canonical,
                title,
                item.author,
                item.summary,
                digest,
                item.published_at,
                now,
                item.platform,
                item.item_type,
                arxiv_id(canonical),
                json.dumps(engagement),
                json.dumps(item.raw),
            ),
        )
        out.append((item_id, True))
    return out


def select_papers(items: list[Item], settings: dict, keep: int) -> list[Item]:
    """arXiv posts hundreds of papers a day: keep those touching followed or emerging topics."""
    followed = set(settings["followed_topics"])
    words = [w.lower() for w in settings["interests"]]
    ranked = []
    for item in items:
        text = f"{item.title}. {item.summary or ''}"
        concepts = set(taxonomy.match(text))
        points = 3 * len(concepts & followed) + 2 * len(concepts & EMERGING)
        points += sum(2 for w in words if w in text.lower())
        points += 2 if capability.claims(item.title, item.summary, item_type="paper") else 0
        points += 1 if "github.com" in text else 0
        points += sum(1 for c in concepts if taxonomy.domain_of(c) in ("inference", "gpu-computing", "llms"))
        if points >= 2:
            ranked.append((points, item))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in ranked[:keep]]


def process(conn: sqlite3.Connection, stored: list[tuple[str, bool]]) -> set[str]:
    """Group new items into developments and recompute every development touched."""
    if not stored:
        return set()
    ctx = Context(conn)
    index = group.Index(conn)
    touched: dict[str, bool] = {}
    for item_id, is_new in stored:
        row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        item = group.item_dict(row)
        if item["item_type"] == "model" and item["platform"] == "huggingface":
            modelsdb.from_hub(conn, item)
        linked = conn.execute(
            "SELECT development_id FROM development_items WHERE item_id=?", (item_id,)
        ).fetchone()
        if linked:
            touched.setdefault(linked[0], False)
            continue
        if not is_new:
            continue
        keys = group.strong_keys(item)
        dev_id, basis = group.key_lookup(conn, keys), "key"
        if not dev_id and item["item_type"] in ("post", "announcement", "manual"):
            dev_id = index.similar(item["title"], item["published_at"] or clock.now_iso())
            basis = "similarity"
        if dev_id:
            group.attach(conn, dev_id, item, keys, basis, ctx.companies.orgs)
            touched.setdefault(dev_id, False)
        else:
            dev_id = group.create(conn, item, keys)
            touched[dev_id] = True
            index.add(dev_id, item["title"], "other", item["published_at"] or clock.now_iso())
    ctx.models = modelsdb.Names(conn)
    for dev_id, created in touched.items():
        developments.refresh(conn, dev_id, ctx, is_new=created)
    return set(touched)


def ingest(conn: sqlite3.Connection, source_id: str, batch: Batch) -> dict:
    """Store everything one fetch returned. Does not commit."""
    items = batch.items
    if source_id == "arxiv":
        source = conn.execute("SELECT config_json FROM sources WHERE id=?", (source_id,)).fetchone()
        keep = json.loads(source[0]).get("keep", 150) if source else 150
        items = select_papers(items, settings_store.stored(conn), keep)
    for entry in batch.bench_models:
        modelsdb.from_listing(conn, entry)
    for record in batch.repos:
        catalog.upsert_repo(conn, record)
    for release in batch.releases:
        catalog.upsert_release(conn, release)
    stored = store_items(conn, source_id, items)
    touched = process(conn, stored)
    prices = sum(catalog.record_price(conn, price) for price in batch.prices)
    results = sum(catalog.upsert_result(conn, result) for result in batch.results)
    for key, value in batch.cursors.items():
        conn.execute(
            "INSERT INTO app_state(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
    technologies.refresh(conn)
    return {
        "new_items": sum(1 for _, is_new in stored if is_new),
        "developments": len(touched),
        "prices": prices,
        "results": results,
    }


# --- source refresh ---------------------------------------------------------------


def adapter_context(conn: sqlite3.Connection, source: sqlite3.Row) -> AdapterContext:
    watched = [dict(r) for r in conn.execute("SELECT * FROM companies WHERE watched=1")]
    cfg = json.loads(source["config_json"])
    if source["adapter"] == "hf_orgs":
        orgs = [c["hf_org"] for c in watched if c["hf_org"]]
        for company in watched:
            orgs += registry.EXTRA_HF_ORGS.get(company["id"], [])
        cfg["orgs"] = orgs
    elif source["adapter"] == "github_orgs":
        cfg["orgs"] = [c["github_org"] for c in watched if c["github_org"]]
    elif source["adapter"] == "github_tracked":
        repos = list(registry.TRACKED_REPOS)
        repos += [
            r[0]
            for r in conn.execute(
                "SELECT entity_id FROM marks WHERE entity_type='repo' AND saved=1 ORDER BY updated_at DESC"
            )
        ]
        cfg["repos"] = list(dict.fromkeys(repos))
    elif source["adapter"] == "openrouter_endpoints":
        cfg["models"] = _listing_ids(conn)
    settings = settings_store.stored(conn)
    meter = None
    if source["adapter"] == "x":
        meter = x_billing.Meter(conn)
        since = {}
        for query in x_billing.queries(conn):
            row = conn.execute("SELECT value FROM app_state WHERE key=?", (x.cursor_key(query),)).fetchone()
            if row:
                since[query] = row[0]
        cfg["since"] = since
    return AdapterContext(
        source=dict(source),
        config=cfg,
        now=clock.now(),
        watched=watched,
        used_models=settings["used_models"],
        x_queries=settings["x_queries"],
        meter=meter,
    )


def _listing_ids(conn: sqlite3.Connection) -> list[str]:
    """OpenRouter ids for the models the owner uses or watches, else the newest open-weight ones."""
    wanted = [group.normal_model(m) for m in settings_store.value(conn, "used_models")]
    for row in conn.execute("SELECT models_json FROM watchlists"):
        for value in json.loads(row[0]):
            name = conn.execute("SELECT name FROM models WHERE id=?", (value,)).fetchone()
            wanted.append(group.normal_model(name[0] if name else value))
    rows = conn.execute(
        "SELECT i.native_id, i.raw_json FROM items i WHERE i.platform='openrouter' ORDER BY i.published_at DESC"
    ).fetchall()
    ids = [r[0] for r in rows if group.normal_model(r[0]) in wanted]
    ids += [
        r[0] for r in conn.execute(
            "SELECT DISTINCT source_url FROM prices WHERE source_name='OpenRouter listing' AND model_name IS NOT NULL"
        ) if group.normal_model(r[0].rsplit("/", 1)[-1]) in wanted
    ]  # fmt: skip
    ids = [i.removeprefix("https://openrouter.ai/") for i in ids]
    if not ids:
        ids = [r[0] for r in rows if json.loads(r[1]).get("open_weights")][:6]
    return list(dict.fromkeys(ids))[:15]


def effective_interval(source: sqlite3.Row, settings: dict) -> int:
    """The owner's per-source choice, else the source's default but never faster than the global one."""
    chosen = json.loads(source["config_json"]).get("owner_interval")
    return chosen or max(source["interval_minutes"], settings["refresh_interval_minutes"])


def refresh_source(conn: sqlite3.Connection, source_id: str) -> dict:
    """One source, start to finish. Commits its own progress so no lock is held during the fetch.

    Failure keeps the last good data, records the reason and backs off; it raises SourceError.
    """
    source = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if source is None:
        raise SourceError("That source no longer exists.", "missing", retryable=False)
    if source["adapter"] == "x" and (blocked := x_billing.blocker(conn)):
        # Refusing to spend is not a source failure, so nothing is recorded or backed off.
        code = "budget" if blocked[0] == "blocked" else "not_configured"
        raise SourceError(blocked[1], code, retryable=False)
    if not registry.configured({"adapter": source["adapter"]}) or source["adapter"] not in registry.FETCHERS:
        raise SourceError("This source is not configured.", "not_configured", retryable=False)
    settings = settings_store.stored(conn)
    now = clock.now()
    interval = effective_interval(source, settings)
    context = adapter_context(conn, source)
    conn.execute("UPDATE sources SET last_attempt_at=? WHERE id=?", (clock.iso(now), source_id))
    conn.commit()
    try:
        batch = registry.FETCHERS[source["adapter"]](context)
        result = ingest(conn, source_id, batch)
    except SourceError as error:
        conn.rollback()
        if error.code != "offline":
            usage.count_requests(conn, source_id, context.requests)
        _record_failure(conn, source, error, interval)
        raise
    except Exception as error:  # noqa: BLE001 — recorded as a source failure and re-raised
        conn.rollback()
        logger.error("Source %s failed while reading: %s", source_id, type(error).__name__)
        wrapped = SourceError(
            f"Richard could not read the source's data ({type(error).__name__}).", "format", retryable=False
        )
        _record_failure(conn, source, wrapped, interval)
        raise wrapped from None
    if batch.error:
        usage.count_requests(conn, source_id, context.requests)
        _record_failure(conn, source, batch.error, interval)
        raise batch.error
    conn.execute(
        "UPDATE sources SET last_success_at=?, next_attempt_at=?, last_error_code=NULL, "
        "last_error_message=NULL, failures=0, item_count=(SELECT count(*) FROM items WHERE source_id=?) "
        "WHERE id=?",
        (clock.iso(clock.now()), clock.iso(now + timedelta(minutes=interval)), source_id, source_id),
    )
    if batch.count() and source["adapter"] in ("epoch", "azure", "github_tracked"):
        conn.execute("UPDATE sources SET item_count=? WHERE id=?", (batch.count(), source_id))
    usage.count_requests(conn, source_id, context.requests)
    conn.commit()
    return result


def _record_failure(conn: sqlite3.Connection, source: sqlite3.Row, error: SourceError, interval: int) -> None:
    failures = source["failures"] + 1
    # A paid source is never retried early: it waits for its full interval.
    wait = interval if source["adapter"] in PAID else min(interval, 15 * 2 ** min(failures - 1, 6))
    seconds = max(wait * 60, error.retry_after or 0)
    conn.execute(
        "UPDATE sources SET last_error_code=?, last_error_message=?, failures=?, next_attempt_at=? WHERE id=?",
        (
            error.code,
            error.message,
            failures,
            clock.iso(clock.now() + timedelta(seconds=seconds)),
            source["id"],
        ),
    )
    if failures == 3 and error.code != "offline":
        from server.intel import alerts

        alerts.raise_alert(
            conn,
            "source_failure",
            f"{source['name']} has failed 3 times",
            error.message,
            "source",
            source["id"],
            f"source:{source['id']}:{clock.now().date().isoformat()}",
        )
    conn.commit()


# --- manual links ------------------------------------------------------------------

# Never fetched: these need a sign-in or forbid automated reads.
NO_FETCH = re.compile(
    r"(^|\.)(x\.com|twitter\.com|reddit\.com|redd\.it|youtube\.com|youtu\.be|linkedin\.com|facebook\.com)$"
)


def page_title(url: str) -> str | None:
    """The <title> of a pasted public page, read once with strict limits. None when not allowed."""
    canonical = safe_canonical(url, upgrade_http=False)
    if not canonical or NO_FETCH.search(urlsplit(canonical).hostname or ""):
        return None
    try:
        result = net.fetch(canonical, public=True, timeout=6, max_bytes=1_500_000, max_redirects=2)
    except net.NetError:
        return None
    if result.status != 200 or "html" not in result.headers.get("content-type", ""):
        return None
    match = re.search(r"(?is)<title[^>]*>(.*?)</title>", result.text[:200_000])
    return clean(match[1], 300) or None if match else None


def add_manual(
    conn: sqlite3.Connection,
    url: str,
    title: str | None,
    excerpt: str | None,
    kind: str | None,
) -> str:
    """A pasted link becomes an item and a development (or joins the one it already belongs to)."""
    canonical = safe_canonical(url, upgrade_http=False)
    if not canonical:
        raise ValueError("Use a public https link. Instagram links are not accepted.")
    name = clean(title, 300) or f"{urlsplit(canonical).hostname}{urlsplit(canonical).path}"[:200]
    item = Item(
        native_id=canonical,
        url=canonical,
        title=name,
        summary=clean(excerpt, 2000) or None,
        published_at=None,
        platform="manual",
        item_type="manual",
        raw={"owner_kind": kind} if kind else {},
    )
    stored = store_items(conn, "manual", [item])
    touched = process(conn, stored)
    row = conn.execute(
        "SELECT di.development_id FROM items i JOIN development_items di ON di.item_id=i.id "
        "WHERE i.source_id='manual' AND i.native_id=?",
        (canonical,),
    ).fetchone()
    dev_id = row[0] if row else next(iter(touched), None)
    if dev_id and kind:
        conn.execute(
            "UPDATE items SET raw_json=json_set(raw_json, '$.owner_kind', ?) "
            "WHERE source_id='manual' AND native_id=?",
            (kind, canonical),
        )
        developments.refresh(conn, dev_id, Context(conn))
    conn.execute(
        "UPDATE sources SET item_count=(SELECT count(*) FROM items WHERE source_id='manual') WHERE id='manual'"
    )
    technologies.refresh(conn)
    return dev_id
