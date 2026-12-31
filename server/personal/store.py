"""Small database helpers shared by the personal modules. Nothing here commits."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timedelta

from server import clock, search, settings_store, taxonomy

_synced: set[str] = set()

# A conversation replaced by a newer revision stays readable but never counts twice.
SUPERSEDED = "(SELECT revision_of FROM conversations WHERE revision_of IS NOT NULL)"


def loads(text, default):
    try:
        value = json.loads(text) if text else default
    except (ValueError, TypeError):
        return default
    return default if value is None else value


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def tz_name(conn: sqlite3.Connection) -> str:
    return settings_store.value(conn, "timezone")


def today(conn: sqlite3.Connection) -> str:
    return clock.local_day(clock.now(), clock.tz(conn))


def day_of(conn: sqlite3.Connection, stamp: str | None) -> str:
    moment = clock.parse(stamp) or clock.now()
    return clock.local_day(moment, clock.tz(conn))


def parse_day(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def day_start(conn: sqlite3.Connection, day: str) -> str:
    """The UTC instant at which a local calendar day begins."""
    return clock.iso(datetime.combine(date.fromisoformat(day), time.min, tzinfo=clock.tz(conn)))


def utc_range(conn: sqlite3.Connection, start: str | None, end: str | None) -> tuple[str | None, str | None]:
    """[low, high) UTC bounds for `from` / `to` values given as local days or instants."""
    low = high = None
    if start:
        day = parse_day(start)
        low = day_start(conn, day.isoformat()) if day and len(start) == 10 else start
    if end:
        day = parse_day(end)
        high = day_start(conn, (day + timedelta(days=1)).isoformat()) if day and len(end) == 10 else end
    return low, high


# --- concepts ------------------------------------------------------------------


def ensure_concepts(conn: sqlite3.Connection) -> None:
    """Copy the taxonomy into the database. Owner choices (curriculum, custom) are never overwritten."""
    path = next((row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main"), "")
    rows = taxonomy.raw()["concepts"]
    count = conn.execute("SELECT count(*) FROM concepts WHERE custom=0").fetchone()[0]
    indexed = conn.execute("SELECT 1 FROM search_map WHERE entity_type='concept' LIMIT 1").fetchone()
    if path in _synced and count >= len(rows) and indexed:  # "delete all" also empties the search index
        return
    for c in rows:
        conn.execute(
            "INSERT INTO concepts(slug, name, domain, parent_slug, aliases_json, prerequisites_json, "
            "importance, in_curriculum, description, custom) VALUES (?,?,?,?,?,?,?,?,?,0) "
            "ON CONFLICT(slug) DO UPDATE SET name=excluded.name, domain=excluded.domain, "
            "parent_slug=excluded.parent_slug, aliases_json=excluded.aliases_json, "
            "prerequisites_json=excluded.prerequisites_json, importance=excluded.importance, "
            "description=excluded.description WHERE concepts.custom=0",
            (
                c["slug"],
                c["name"],
                c["domain"],
                c.get("parent"),
                dumps([a.lstrip("=") for a in c.get("aliases", [])]),
                dumps(c.get("prerequisites", [])),
                c.get("importance", "useful"),
                int(bool(c.get("curriculum"))),
                c.get("description"),
            ),
        )
        search.upsert(
            conn,
            "concept",
            c["slug"],
            c["name"],
            c.get("description"),
            [a.lstrip("=") for a in c.get("aliases", [])],
            None,
            search.route_for("concept", c["slug"]),
        )
    _synced.add(path)


def concept_map(conn: sqlite3.Connection) -> dict[str, dict]:
    """Every concept (taxonomy and custom) with its current state."""
    ensure_concepts(conn)
    rows = conn.execute(
        "SELECT c.*, s.status, s.status_source, s.owner_status, s.self_reported, s.mentions, s.questions, "
        "s.confusions, s.applied, s.implemented, s.demonstrated, s.first_seen_at, s.last_seen_at "
        "FROM concepts c LEFT JOIN concept_state s ON s.slug=c.slug ORDER BY c.rowid"
    )
    out = {}
    for row in rows:
        item = dict(row)
        item["aliases"] = loads(item.pop("aliases_json"), [])
        item["prerequisites"] = loads(item.pop("prerequisites_json"), [])
        item["status"] = item["status"] or "unexplored"
        item["status_source"] = item["status_source"] or "derived"
        for key in ("mentions", "questions", "confusions", "applied", "implemented", "demonstrated"):
            item[key] = item[key] or 0
        out[item["slug"]] = item
    return out


def ref(concept: dict) -> dict:
    return {
        "slug": concept["slug"],
        "name": concept["name"],
        "domain": concept["domain"],
        "status": concept["status"],
    }


def concept_refs(conn: sqlite3.Connection, slugs, concepts: dict | None = None) -> list[dict]:
    concepts = concepts if concepts is not None else concept_map(conn)
    return [ref(concepts[s]) for s in dict.fromkeys(slugs or []) if s in concepts]


def matcher_for(conn: sqlite3.Connection) -> taxonomy.Matcher:
    """The taxonomy matcher, plus the owner's custom concepts."""
    custom = conn.execute("SELECT slug, name, domain, aliases_json FROM concepts WHERE custom=1").fetchall()
    if not custom:
        return taxonomy.matcher()
    extra = [
        {"slug": r["slug"], "name": r["name"], "domain": r["domain"], "aliases": loads(r["aliases_json"], [])}
        for r in custom
    ]
    return taxonomy.Matcher([*taxonomy.raw()["concepts"], *extra])


def curriculum(conn: sqlite3.Connection, concepts: dict | None = None) -> list[str]:
    """The owner's selected concepts: the settings list when set, else the per-concept flags."""
    concepts = concepts if concepts is not None else concept_map(conn)
    chosen = [s for s in settings_store.value(conn, "curriculum") if s in concepts]
    return chosen or [s for s, c in concepts.items() if c["in_curriculum"]]


# --- references and search --------------------------------------------------------

_TABLES = {
    "conversation": ("conversations", "title"),
    "activity": ("activities", "title"),
    "project": ("projects", "name"),
    "experiment": ("experiments", "title"),
    "resource": ("resources", "title"),
}


def entity_ref(entity_type: str, entity_id: str, title: str) -> dict:
    return {
        "type": entity_type,
        "id": entity_id,
        "title": title,
        "route": search.route_for(entity_type, entity_id),
    }


def lookup_ref(conn: sqlite3.Connection, entity_type: str | None, entity_id: str | None) -> dict | None:
    """An EntityRef for a stored record, or None when it no longer exists."""
    if not entity_type or not entity_id:
        return None
    if entity_type == "development":
        row = conn.execute("SELECT title FROM developments WHERE id=?", (entity_id,)).fetchone()
    elif entity_type == "concept":
        row = conn.execute("SELECT name FROM concepts WHERE slug=?", (entity_id,)).fetchone()
    elif entity_type in _TABLES:
        table, column = _TABLES[entity_type]
        row = conn.execute(f"SELECT {column} FROM {table} WHERE id=?", (entity_id,)).fetchone()
    else:
        return None
    return entity_ref(entity_type, entity_id, row[0]) if row else None


def project_ref(conn: sqlite3.Connection, project_id: str | None) -> dict | None:
    if not project_id:
        return None
    row = conn.execute("SELECT name FROM projects WHERE id=?", (project_id,)).fetchone()
    return {"id": project_id, "name": row[0]} if row else None
