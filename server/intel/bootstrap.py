"""Runs once per workspace per process, after migrations. Idempotent: owner choices survive."""

import json
import logging
import sqlite3

from server import clock
from server.intel import registry
from server.intel.textutil import slug

logger = logging.getLogger(__name__)


def state(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM app_state WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def set_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO app_state(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def seed_definitions(conn: sqlite3.Connection) -> None:
    for cid, name, kind, url, github_org, hf_org, aliases, watched in registry.COMPANIES:
        conn.execute(
            "INSERT INTO companies(id, name, kind, url, github_org, hf_org, aliases_json, watched, builtin) "
            "VALUES (?,?,?,?,?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET name=excluded.name, "
            "aliases_json=excluded.aliases_json WHERE companies.builtin=1",
            (cid, name, kind, url, github_org, hf_org, json.dumps(aliases), watched),
        )
    for row in registry.BENCHMARKS:
        conn.execute(
            "INSERT INTO benchmarks(id, name, category, unit, higher_is_better, url, contamination_note) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, "
            "category=excluded.category, url=excluded.url, contamination_note=excluded.contamination_note",
            row,
        )
    for source in registry.sources():
        conn.execute(
            "INSERT INTO sources(id, name, kind, category, platform, url, enabled, requires_key, "
            "interval_minutes, company_id, adapter, config_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, url=excluded.url, adapter=excluded.adapter, "
            "kind=excluded.kind, category=excluded.category, platform=excluded.platform, "
            "requires_key=excluded.requires_key",
            (
                source["id"],
                source["name"],
                source["kind"],
                source["category"],
                source["platform"],
                source["url"],
                source["enabled"],
                source["requires_key"],
                source["interval_minutes"],
                source["company_id"],
                source["adapter"],
                json.dumps(source["config"]),
            ),
        )
    seed_technologies(conn)
    if not state(conn, "watchlist_seeded"):
        now = clock.now_iso()
        watched = [c[0] for c in registry.COMPANIES if c[7]]
        conn.execute(
            "INSERT OR IGNORE INTO watchlists(id, name, companies_json, topics_json, models_json, "
            "notify_json, created_at, updated_at) VALUES ('wl_default', 'Labs I follow', ?, '[]', '[]', ?, ?, ?)",
            (
                json.dumps(watched),
                json.dumps(
                    {"breaking": True, "models": True, "papers": False, "pricing": True,
                     "github": False, "people": True}
                ),
                now,
                now,
            ),
        )  # fmt: skip
        set_state(conn, "watchlist_seeded", now)


def seed_technologies(conn: sqlite3.Connection) -> None:
    now = clock.now_iso()
    for tech_id, name, aliases in registry.TECHNOLOGIES:
        conn.execute(
            "INSERT OR IGNORE INTO technologies(id, name, concept_slug, aliases_json, updated_at) "
            "VALUES (?,?,?,?,?)",
            (slug(tech_id), name, tech_id, json.dumps(aliases), now),
        )


def run(conn: sqlite3.Connection, workspace: str) -> None:
    seed_definitions(conn)
    conn.commit()
    if workspace != "sample" or state(conn, "sample_seeded"):
        return
    from server.sample import intel_seed

    intel_seed.seed(conn, now=clock.now())
    conn.commit()
    try:
        from server.sample import personal_seed

        personal_seed.seed(conn, now=clock.now())
    except Exception as error:  # noqa: BLE001 — the sample must open even if one half fails
        conn.rollback()
        logger.error("Personal sample seed failed: %s", type(error).__name__)
    set_state(conn, "sample_seeded", clock.now_iso())
    intel_seed.rescore(conn)
    conn.commit()
