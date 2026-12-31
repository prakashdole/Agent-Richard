"""Recompute one development from its items: title, class, evidence, entities, scores, index."""

import json
import sqlite3
from datetime import timedelta
from urllib.parse import urlsplit

from server import clock, search, taxonomy
from server.intel import alerts, classify, entities, group, rank
from server.intel.context import Context
from server.intel.textutil import clean

POPULARITY = ("hn_points", "hf_upvotes", "stars", "hf_likes")
WEAK_KINDS = ("other", "social")


def _as_item(row: dict) -> dict:
    return {
        **row,
        "url": row["canonical_url"] if row["platform"] not in classify.SOCIAL_PLATFORMS else row["url"],
    }


def _title_and_summary(primary: dict, items: list[dict]) -> tuple[str, str | None]:
    raw = primary["raw"]
    tagged = [i for i in items if i["item_type"] == "release"]
    if primary["item_type"] == "release" and len(tagged) > 1:
        latest = max(tagged, key=lambda i: (i["published_at"] or "", i["native_id"]))
        notes = dict.fromkeys(note for i in tagged for note in i["raw"].get("highlights") or [])
        name = latest["raw"]["repo"].split("/", 1)[1]
        summary = clean("; ".join(notes), 900) or primary["summary"]
        return f"{name}: {len(tagged)} releases in a day, latest {latest['raw']['tag']}", summary
    if primary["item_type"] == "model" and primary["platform"] == "huggingface":
        org, _, name = primary["title"].partition("/")
        facts = [raw.get("pipeline_tag")]
        if raw.get("params_total"):
            facts.append(f"{raw['params_total'] / 1e9:.1f}B parameters (safetensors)")
        if raw.get("license"):
            facts.append(f"licence {raw['license']}")
        summary = " · ".join(f for f in facts if f) or None
        return f"{name}: new model from {org} on Hugging Face", summary
    return primary["title"], primary["summary"]


def facts_of(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    """The ranking input for a stored development."""
    extra = json.loads(row["entities_json"])
    return {
        "kind": row["kind"],
        "subkinds": json.loads(row["subkinds_json"]),
        "evidence": row["evidence"],
        "title": row["title"],
        "summary": row["summary"],
        "concepts": json.loads(row["concepts_json"]),
        "companies": json.loads(row["companies_json"]),
        "published_at": row["published_at"],
        "first_seen_at": row["first_seen_at"],
        **extra,
    }


def score(conn: sqlite3.Connection, dev_id: str, ctx: Context) -> tuple[int, dict, dict]:
    row = conn.execute("SELECT * FROM developments WHERE id=?", (dev_id,)).fetchone()
    dev = facts_of(conn, row)
    values = rank.factors(dev, ctx.profile, ctx.now)
    global_score, personal_score = rank.scores(values, ctx.weights)
    conn.execute(
        "UPDATE developments SET factors_json=?, global_score=?, personal_score=? WHERE id=?",
        (json.dumps(values), global_score, personal_score, dev_id),
    )
    return global_score, values, dev


def refresh(conn: sqlite3.Connection, dev_id: str, ctx: Context, *, is_new: bool = False) -> None:
    row = conn.execute("SELECT * FROM developments WHERE id=?", (dev_id,)).fetchone()
    if row is None:
        return
    items = group.items_of(conn, dev_id)
    if row["status"] != "active" or not items:
        if not items and row["status"] == "active":
            conn.execute("UPDATE developments SET status='merged' WHERE id=?", (dev_id,))
        search.delete(conn, "development", dev_id)
        entities.upsert_capability(conn, conn.execute(
            "SELECT * FROM developments WHERE id=?", (dev_id,)).fetchone(), [], [], None)  # fmt: skip
        return
    primary = next((i for i in items if i["role"] == "origin"), items[0])
    title, summary = _title_and_summary(primary, items)
    if not summary:
        summary = next((i["summary"] for i in items if i["summary"]), None)

    kind, subkinds = classify.classify(_as_item(primary))
    if kind in WEAK_KINDS:
        for item in items:
            other, extra = classify.classify(_as_item(item))
            if other not in WEAK_KINDS:
                kind, subkinds = other, extra
                break
    # A kind the owner chose when pasting the link stays, whatever later items say.
    kind = next((i["raw"]["owner_kind"] for i in items if i["raw"].get("owner_kind")), kind)
    for item in items:
        if item["platform"] in classify.SOCIAL_PLATFORMS:
            labels = [name for name, pattern in classify.SOCIAL_LABELS if pattern.search(item["title"])]
            subkinds = list(dict.fromkeys([*subkinds, *labels]))

    source_company = conn.execute(
        "SELECT company_id FROM sources WHERE id=?", (primary["source_id"],)
    ).fetchone()
    source_company = source_company[0] if source_company else None
    # A company's own feed is its own channel; otherwise judge by where the link points.
    official = (True, source_company) if source_company else None
    for item in [] if official else [primary, *items]:
        if item["platform"] in classify.SOCIAL_PLATFORMS:
            target = item["raw"].get("target")
        else:
            target = item["canonical_url"]
        found, company = classify.official_company(target, ctx.companies.orgs)
        if found:
            official = (True, company)
            break
    replications = sum(1 for i in items if i["role"] == "replication" and i["independent"])
    if any(i["role"] == "disagreement" for i in items):
        evidence, reason = "disputed", "A linked source disputes it or could not reproduce it."
    elif replications:
        evidence, reason = "independent_test", "A separate party reports testing it under stated conditions."
    else:
        evidence, reason = classify.evidence_of(primary, bool(official))
        if primary["platform"] in ("arxiv", "huggingface") and primary["item_type"] == "paper":
            evidence = "author_report"
    if kind == "capability" and evidence in ("author_report", "unverified"):
        evidence, reason = "demo_only", "Claimed by its source; no independent reproduction is recorded."
    if evidence == "rumour" and "rumour" not in subkinds:
        subkinds.append("rumour")

    text = f"{title}. {summary or ''}"
    hub_model = primary["item_type"] == "model" and primary["platform"] == "huggingface"
    concepts = taxonomy.match(" . ".join([title, summary or "", *(i["title"] for i in items[:4])]))[:12]
    # "on Hugging Face" says where a model is hosted, not who made it: use the publishing organisation.
    if hub_model:
        company = ctx.companies.orgs.get((primary["author"] or "").lower())
        companies, source_company = [company] if company else [], None
        official = official if company else None
    else:
        companies = ctx.companies.find(f"{title}. {(summary or '')[:300]}")
    for company in (official[1] if official else None, source_company):
        if company and company not in companies:
            companies.insert(0, company)
    models = ctx.models.find(text)
    if primary["item_type"] == "model" and primary["raw"].get("model_id"):
        models = ctx.models.find(primary["raw"]["model_id"].split("/", 1)[1]) or models

    independent = {
        group.speaker(item)
        for item in items
        if item["independent"] and item["role"] != "repost" and group.speaker(item) != group.speaker(primary)
    }
    popularity: dict[str, int] = {}
    for item in items:
        for key in POPULARITY:
            number = item["engagement"].get(key)
            if isinstance(number, int | float):
                popularity[key] = max(popularity.get(key, 0), int(number))
    extra = {
        "engines": classify.engines_in(text),
        "gpus": classify.gpus_in(text),
        "model_names": [name for _, name in models],
        "technologies": ctx.technologies.match(text, concepts),
        "independent_count": len(independent),
        "replication_count": replications,
        "source_count": len(items),
        "discussions": sum(1 for i in items if i["platform"] in classify.SOCIAL_PLATFORMS),
        "popularity": popularity,
        "official": bool(official),
    }
    published = primary["published_at"]
    social_text = " ".join(i["title"] for i in items if i["platform"] in classify.SOCIAL_PLATFORMS)
    values = {
        "kind": kind,
        "subkinds_json": json.dumps(subkinds),
        "title": clean(title, 300),
        "summary": summary,
        "primary_url": primary["canonical_url"],
        "primary_item_id": primary["id"],
        "published_at": published,
        "event_at": published or row["first_seen_at"],
        "evidence": evidence,
        "credibility_reason": reason,
        "concepts_json": json.dumps(concepts),
        "companies_json": json.dumps(companies),
        "models_json": json.dumps([model_id for model_id, _ in models]),
        "entities_json": json.dumps(extra),
        "sentiment": classify.sentiment_of(social_text) if social_text else "unknown",
    }
    changed = [k for k, v in values.items() if row[k] != v]
    if changed:
        stamp = row["last_updated_at"] if is_new else clock.now_iso()
        conn.execute(
            f"UPDATE developments SET {', '.join(k + '=?' for k in changed)}, last_updated_at=?, "
            "version=version+? WHERE id=?",
            (*[values[k] for k in changed], stamp, 0 if is_new else 1, dev_id),
        )
        if not is_new and "evidence" in changed:
            group.add_version(conn, dev_id, f"Evidence changed from {row['evidence']} to {evidence}")
        if not is_new and "title" in changed:
            group.add_version(conn, dev_id, "Title updated by a more authoritative source")
    if is_new:
        host = urlsplit(primary["url"]).hostname
        group.add_version(conn, dev_id, f"First seen from {host}")

    global_score, factor_values, dev = score(conn, dev_id, ctx)
    if kind == "model_release":
        for model_id, _ in models[:1]:
            conn.execute("UPDATE models SET development_id=? WHERE id=?", (dev_id, model_id))
    entities.store_claims(conn, dev_id, items, evidence)
    current = conn.execute("SELECT * FROM developments WHERE id=?", (dev_id,)).fetchone()
    model_names = [name for _, name in models]
    channel = ctx.companies.names.get(official[1]) if official and official[1] else None
    entities.upsert_capability(conn, current, items, model_names, channel)
    labs = [ctx.companies.names[c] for c in companies if c in ctx.companies.names]
    org = next((i["raw"].get("org") for i in items if i["raw"].get("org")), None)
    entities.upsert_paper(conn, current, items, [org] if org else labs)
    search.upsert(
        conn,
        "development",
        dev_id,
        current["title"],
        " ".join(filter(None, [summary, *(i["title"] for i in items[1:6])])),
        [kind, *subkinds, *concepts, *model_names],
        clock.day_of(current["event_at"], clock.tz(conn)),
        search.route_for("development", dev_id),
    )
    _alerts(conn, ctx, current, dev, factor_values, global_score)


def _alerts(conn, ctx: Context, row, dev: dict, values: dict, global_score: int) -> None:
    """Breaking, watchlist and used-model alerts, only for things from the last 3 days.

    Dedupe keys make each alert fire once, even when later coverage refreshes the development.
    """
    moment = clock.parse(row["event_at"])
    if not moment or (ctx.now - moment).days > 3:
        return
    dev_id, title = row["id"], row["title"]
    breaking = rank.is_breaking(global_score, values, dev, ctx.now)
    if breaking:
        alerts.raise_alert(
            conn, "breaking", title, rank.top_reasons(values)[0], "development", dev_id, f"breaking:{dev_id}"
        )
    if rank.watch_only(values):
        return
    notify_key = {
        "model_release": "models", "paper": "papers", "pricing": "pricing", "repo": "github",
        "inference": "github", "industry": "people",
    }.get(row["kind"])  # fmt: skip
    companies, concepts = set(dev["companies"]), set(dev["concepts"])
    if row["kind"] == "industry" and not {"researcher_move", "hiring"} & set(dev["subkinds"]):
        notify_key = None
    for watch in ctx.watchlists:
        wanted = notify_key and watch["notify"].get(notify_key)
        if not wanted and not (breaking and watch["notify"].get("breaking")):
            continue
        hit = companies & watch["companies"] or concepts & watch["topics"]
        if hit and wanted:
            first = min(hit)
            name = ctx.companies.names.get(first, first)
            alerts.raise_alert(
                conn, "watchlist", title, f"Watchlist: {name}", "development", dev_id, f"watch:{dev_id}"
            )
    hay = rank.Haystack(dev)
    used = next((m for m, _ in rank._names(ctx.profile.get("used_models")) if hay.has(m)), None)
    if used:
        alerts.raise_alert(
            conn, "model_update", title, f"Mentions {used}, a model you use.", "development", dev_id,
            f"model:{dev_id}",
        )  # fmt: skip


def rescore(conn: sqlite3.Connection, ctx: Context | None = None, days: int = 90) -> int:
    """Recompute factors and scores for recent developments (profile or weights changed)."""
    ctx = ctx or Context(conn)
    since = clock.iso(ctx.now - timedelta(days=days))
    ids = [
        r[0]
        for r in conn.execute("SELECT id FROM developments WHERE status='active' AND event_at >= ?", (since,))
    ]
    for dev_id in ids:
        score(conn, dev_id, ctx)
    return len(ids)
