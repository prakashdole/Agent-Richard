"""Repositories, releases, prices and benchmark results."""

import json
import re
import sqlite3

from server import clock, search, settings_store
from server.ids import new_id
from server.intel import alerts, modelsdb
from server.intel.group import normal_model


def maintenance(pushed_at: str | None, archived: bool) -> str:
    """active: pushed within 30 days; slowing: within 180; stale: older."""
    if archived:
        return "archived"
    moment = clock.parse(pushed_at)
    if not moment:
        return "unknown"
    age = (clock.now() - moment).days
    return "active" if age <= 30 else "slowing" if age <= 180 else "stale"


def repo_category(repo_id: str, description: str | None, topics: list[str]) -> str:
    text = f"{repo_id} {description or ''} {' '.join(topics)}".lower()
    rules = [
        ("mcp_server", r"\bmcp\b|model-context-protocol"),
        ("agent_skill", r"agent[- ]skills?"),
        (
            "inference",
            r"inference|serving|vllm|sglang|llama\.cpp|tensorrt|quanti[sz]|kernel|flash-?attention|triton",
        ),
        ("agent", r"\bagents?\b|agentic"),
        ("training", r"training|fine[- ]?tun"),
        ("sdk", r"\bsdk\b|client library"),
        ("research", r"paper|arxiv|official implementation"),
        ("tool", r"\btool|\bcli\b|\bapp\b|editor"),
    ]
    return next((name for name, pattern in rules if re.search(pattern, text)), "other")


def upsert_repo(conn: sqlite3.Connection, record: dict) -> None:
    now = clock.now_iso()
    topics = record.get("topics") or []
    state = maintenance(record.get("pushed_at"), record.get("archived", False))
    category = repo_category(record["id"], record.get("description"), topics)
    if record.get("fork"):
        category = "fork"
    conn.execute(
        "INSERT INTO repos(id, url, description, stars, forks, language, topics_json, created_at, pushed_at, "
        "archived, category, maintenance, first_seen_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET description=excluded.description, stars=excluded.stars, "
        "forks=excluded.forks, language=excluded.language, topics_json=excluded.topics_json, "
        "created_at=excluded.created_at, pushed_at=excluded.pushed_at, archived=excluded.archived, "
        "category=excluded.category, maintenance=excluded.maintenance, updated_at=excluded.updated_at",
        (
            record["id"],
            record["url"],
            record.get("description"),
            record.get("stars"),
            record.get("forks"),
            record.get("language"),
            json.dumps(topics),
            record.get("created_at"),
            record.get("pushed_at"),
            int(record.get("archived", False)),
            category,
            state,
            now,
            now,
        ),
    )
    if isinstance(record.get("stars"), int):
        day = clock.local_day(clock.now(), clock.tz(conn))
        conn.execute(
            "INSERT INTO repo_snapshots(repo_id, day, stars) VALUES (?,?,?) "
            "ON CONFLICT(repo_id, day) DO UPDATE SET stars=excluded.stars",
            (record["id"], day, record["stars"]),
        )
    index_repo(conn, record["id"])


def index_repo(conn: sqlite3.Connection, repo_id: str) -> None:
    row = conn.execute("SELECT * FROM repos WHERE id=?", (repo_id,)).fetchone()
    search.upsert(
        conn,
        "repo",
        repo_id,
        repo_id,
        row["description"],
        json.loads(row["topics_json"]),
        clock.day_of(row["created_at"], clock.tz(conn)),
        search.route_for("repo", repo_id),
    )


def upsert_release(conn: sqlite3.Connection, release: dict) -> None:
    repo_id = release["repo_id"]
    if not conn.execute("SELECT 1 FROM repos WHERE id=?", (repo_id,)).fetchone():
        now = clock.now_iso()
        conn.execute(
            "INSERT INTO repos(id, url, category, first_seen_at, updated_at) VALUES (?,?,?,?,?)",
            (repo_id, f"https://github.com/{repo_id}", repo_category(repo_id, None, []), now, now),
        )
        index_repo(conn, repo_id)
    conn.execute(
        "INSERT INTO releases(id, repo_id, tag, name, published_at, url, highlights_json) VALUES (?,?,?,?,?,?,?) "
        "ON CONFLICT(repo_id, tag) DO UPDATE SET name=excluded.name, published_at=excluded.published_at, "
        "url=excluded.url, highlights_json=excluded.highlights_json",
        (
            new_id("rel"),
            repo_id,
            release["tag"],
            release.get("name"),
            release.get("published_at"),
            release["url"],
            json.dumps(release.get("highlights") or []),
        ),
    )
    latest = conn.execute(
        "SELECT tag, published_at, url FROM releases WHERE repo_id=? ORDER BY published_at DESC LIMIT 1",
        (repo_id,),
    ).fetchone()
    conn.execute("UPDATE repos SET latest_release_json=? WHERE id=?", (json.dumps(dict(latest)), repo_id))
    stored = conn.execute(
        "SELECT id FROM releases WHERE repo_id=? AND tag=?", (repo_id, release["tag"])
    ).fetchone()
    search.upsert(
        conn,
        "release",
        stored[0],
        f"{repo_id} {release['tag']}",
        " ".join(release.get("highlights") or []),
        [repo_id],
        clock.day_of(release.get("published_at"), clock.tz(conn)),
        search.route_for("release", stored[0]),
    )


def _watched_models(conn: sqlite3.Connection) -> set[str]:
    names = {normal_model(n) for n in settings_store.value(conn, "used_models")}
    for row in conn.execute("SELECT models_json FROM watchlists"):
        for value in json.loads(row[0]):
            match = conn.execute("SELECT name FROM models WHERE id=?", (value,)).fetchone()
            names.add(normal_model(match[0] if match else value))
    return names - {""}


def record_price(conn: sqlite3.Connection, price: dict) -> bool:
    """Append when the price changed (history is never rewritten). Returns True when appended."""
    if not price.get("price", 0) > 0:
        return False
    latest = conn.execute(
        "SELECT price FROM prices WHERE model_name IS ? AND provider=? AND kind=? AND gpu IS ? "
        "ORDER BY observed_at DESC, id DESC LIMIT 1",
        (price.get("model_name"), price["provider"], price["kind"], price.get("gpu")),
    ).fetchone()
    if latest and abs(latest[0] - price["price"]) < 1e-9:
        return False
    model_id = None
    if price.get("model_name"):
        row = conn.execute(
            "SELECT id FROM models WHERE key=?", (normal_model(price["model_name"]),)
        ).fetchone()
        model_id = row[0] if row else None
    price_id = new_id("prc")
    conn.execute(
        "INSERT INTO prices(id, model_id, model_name, provider, kind, price, currency, unit, gpu, observed_at, "
        "source_url, source_name) VALUES (?,?,?,?,?,?, 'USD', ?,?,?,?,?)",
        (
            price_id,
            model_id,
            price.get("model_name"),
            price["provider"],
            price["kind"],
            price["price"],
            price["unit"],
            price.get("gpu"),
            price["observed_at"],
            price["source_url"],
            price["source_name"],
        ),
    )
    name = price.get("model_name")
    if latest and price["price"] < latest[0] and name and normal_model(name) in _watched_models(conn):
        change = (price["price"] - latest[0]) / latest[0] * 100
        alerts.raise_alert(
            conn,
            "price_drop",
            f"{name} {price['kind'].replace('_', ' ')} price fell {abs(change):.0f}% at {price['provider']}",
            f"${latest[0]:g} → ${price['price']:g} ({price['unit'].replace('_', ' ')})",
            "model" if model_id else "price",
            model_id or price_id,
            f"price:{name}:{price['provider']}:{price['kind']}:{price['price']}",
        )
    return True


def upsert_result(conn: sqlite3.Connection, result: dict) -> bool:
    """Store one attributed benchmark score against its model."""
    developer = modelsdb.developer_id(conn, result.get("org"))
    row = modelsdb._find(conn, result["model_name"], developer)
    if row is None:
        row = modelsdb._find(conn, result.get("listing_id") or result["model_name"], developer)
    if row is None:
        return False
    if not conn.execute("SELECT 1 FROM benchmarks WHERE id=?", (result["benchmark_id"],)).fetchone():
        return False
    existing = conn.execute(
        "SELECT id, score FROM benchmark_results WHERE dedupe_key=?", (result["dedupe_key"],)
    ).fetchone()
    if existing:
        if existing["score"] != result["score"]:
            conn.execute(
                "UPDATE benchmark_results SET score=?, retrieved_at=? WHERE id=?",
                (result["score"], result["retrieved_at"], existing["id"]),
            )
        return False
    conn.execute(
        "INSERT INTO benchmark_results(id, benchmark_id, model_id, score, unit, reported_by, source_url, "
        "source_name, retrieved_at, evaluated_at, config_json, created_at, dedupe_key) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            new_id("bmr"),
            result["benchmark_id"],
            row["id"],
            result["score"],
            result["unit"],
            result["reported_by"],
            result["source_url"],
            result["source_name"],
            result["retrieved_at"],
            result.get("evaluated_at"),
            json.dumps(result.get("config") or {}),
            clock.now_iso(),
            result["dedupe_key"],
        ),
    )
    return True
