"""Development list and detail queries."""

import json
import logging
import sqlite3
from datetime import timedelta

from server import clock, search, settings_store
from server.errors import not_found
from server.intel import group, rank
from server.intel.context import build_profile
from server.intel.developments import facts_of
from server.intel.serialize import NEW_SQL, Serializer, holders, new_rule

logger = logging.getLogger(__name__)
ORDER = {
    "importance": "d.global_score DESC, d.event_at DESC, d.id",
    "relevance": "d.personal_score DESC, d.event_at DESC, d.id",
    "newest": "d.event_at DESC, d.id",
}


def muted_sources(conn: sqlite3.Connection) -> list[str]:
    ids = [r[0] for r in conn.execute("SELECT id FROM sources WHERE muted=1")]
    return list(dict.fromkeys([*ids, *settings_store.value(conn, "muted_sources")]))


def visibility(conn: sqlite3.Connection, include_hidden: bool) -> tuple[list[str], list]:
    """Conditions that drop merged, hidden and fully muted developments."""
    where, params = ["d.status='active'"], []
    if not include_hidden:
        where.append(
            "NOT EXISTS (SELECT 1 FROM marks m WHERE m.entity_type='development' AND m.entity_id=d.id "
            "AND m.hidden=1)"
        )
        muted = muted_sources(conn)
        if muted:
            where.append(
                "EXISTS (SELECT 1 FROM development_items di JOIN items i ON i.id=di.item_id "
                f"WHERE di.development_id=d.id AND i.source_id NOT IN ({holders(muted)}))"
            )
            params += muted
    return where, params


def developments(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    topic: str | None = None,
    source: str | None = None,
    company: str | None = None,
    model: str | None = None,
    kind: str | None = None,
    subkind: str | None = None,
    evidence: str | None = None,
    sort: str = "importance",
    saved: bool = False,
    include_hidden: bool = False,
    new_since_visit: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    where, params = visibility(conn, include_hidden)
    if q:
        expression = search.match_expression(q)
        if expression is None:
            return [], 0
        where.append(
            "d.id IN (SELECT entity_id FROM search_index WHERE search_index MATCH ? AND entity_type='development')"
        )
        params.append(expression)
    if new_since_visit:
        where.append(NEW_SQL)
        params += new_rule(conn)
    start, end = clock.bounds(date_from, date_to, clock.tz(conn))
    if start:
        where.append("d.event_at >= ?")
        params.append(start)
    if end:
        where.append("d.event_at <= ?")
        params.append(end)
    for column, value in (("concepts_json", topic), ("companies_json", company), ("models_json", model),
                          ("subkinds_json", subkind)):  # fmt: skip
        if value:
            where.append(f"instr(d.{column}, ?) > 0")
            params.append(json.dumps(value))
    for column, value in (("kind", kind), ("evidence", evidence)):
        wanted = [v for v in (value or "").split(",") if v]
        if wanted:
            where.append(f"d.{column} IN ({holders(wanted)})")
            params += wanted
    if source:
        where.append(
            "EXISTS (SELECT 1 FROM development_items di JOIN items i ON i.id=di.item_id "
            "WHERE di.development_id=d.id AND i.source_id=?)"
        )
        params.append(source)
    if saved:
        where.append(
            "EXISTS (SELECT 1 FROM marks m WHERE m.entity_type='development' AND m.entity_id=d.id AND m.saved=1)"
        )
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT count(*) FROM developments d WHERE {clause}", params).fetchone()[0]
    serializer = Serializer(conn, build_profile(conn))
    if sort == "relevance":
        ids = _by_live_relevance(conn, serializer, clause, params)[offset : offset + limit]
    else:
        ids = [
            r[0]
            for r in conn.execute(
                f"SELECT d.id FROM developments d WHERE {clause} "
                f"ORDER BY {ORDER.get(sort, ORDER['importance'])} LIMIT ? OFFSET ?",
                (*params, limit, offset),
            )
        ]
    return serializer.summaries(ids), total


RELEVANCE_CANDIDATES = 2000


def _by_live_relevance(conn, serializer: Serializer, clause: str, params: list) -> list[str]:
    """Order by today's profile: stored scores lag behind what the owner just recorded."""
    rows = conn.execute(
        f"SELECT d.* FROM developments d WHERE {clause} ORDER BY d.event_at DESC LIMIT ?",
        (*params, RELEVANCE_CANDIDATES),
    ).fetchall()
    ranked = [(serializer.values(row, facts_of(conn, row))[2], row["event_at"], row["id"]) for row in rows]
    ranked.sort(reverse=True)
    return [dev_id for _, _, dev_id in ranked]


def _sources(conn: sqlite3.Connection, items: list[dict]) -> list[dict]:
    names = dict(conn.execute("SELECT id, name FROM sources").fetchall())
    order = {"origin": 0, "replication": 1, "disagreement": 2, "update": 3, "coverage": 4, "repost": 5}
    return [
        {
            "item_id": i["id"],
            "source_id": i["source_id"],
            "source_name": names.get(i["source_id"], i["platform"]),
            "platform": i["platform"],
            "url": i["url"],
            "title": i["title"],
            "author": i["author"],
            "published_at": i["published_at"],
            "fetched_at": i["fetched_at"],
            "role": i["role"],
            "independent": bool(i["independent"]),
            "suggested": bool(i["suggested"]),
            "merge_basis": i["basis"],
        }
        for i in sorted(items, key=lambda i: (order.get(i["role"], 9), i["published_at"] or "", i["id"]))
    ]


def related_ids(conn: sqlite3.Connection, row: sqlite3.Row, limit: int = 6) -> list[str]:
    """Developments sharing models, technologies, companies or concepts in the last 90 days."""
    concepts = set(json.loads(row["concepts_json"]))
    models = set(json.loads(row["models_json"]))
    companies = set(json.loads(row["companies_json"]))
    technologies = set(json.loads(row["entities_json"]).get("technologies") or [])
    if not (concepts or models or technologies):
        return []
    since = clock.iso(clock.now() - timedelta(days=90))
    where, params = visibility(conn, False)
    scored = []
    for other in conn.execute(
        "SELECT d.id, d.concepts_json, d.models_json, d.companies_json, d.entities_json, d.event_at "
        f"FROM developments d WHERE {' AND '.join(where)} AND d.id != ? AND d.event_at >= ?",
        (*params, row["id"], since),
    ):
        points = 4 * len(models & set(json.loads(other["models_json"])))
        points += 2 * len(technologies & set(json.loads(other["entities_json"]).get("technologies") or []))
        points += len(concepts & set(json.loads(other["concepts_json"])))
        points += bool(companies & set(json.loads(other["companies_json"])))
        if points >= 3:
            scored.append((points, other["event_at"], other["id"]))
    scored.sort(reverse=True)
    return [dev_id for _, _, dev_id in scored[:limit]]


def _personal_links(conn: sqlite3.Connection, dev_id: str) -> list[dict]:
    try:
        from server.personal.connect import links_for_development

        return links_for_development(conn, dev_id)
    except Exception as error:  # noqa: BLE001 — the development still opens without personal links
        logger.warning("Personal links unavailable: %s", type(error).__name__)
        return []


def development_detail(conn: sqlite3.Connection, dev_id: str) -> dict:
    row = conn.execute("SELECT * FROM developments WHERE id=?", (dev_id,)).fetchone()
    for _ in range(5):
        if not row or row["status"] == "active" or not row["merged_into"]:
            break
        row = conn.execute("SELECT * FROM developments WHERE id=?", (row["merged_into"],)).fetchone()
    if not row or row["status"] != "active":
        raise not_found("Development")
    serializer = Serializer(conn, build_profile(conn))
    summary = serializer.summaries([row["id"]])[0]
    values, _, _ = serializer.values(row, facts_of(conn, row))
    claims = [
        {
            "id": c["id"],
            "assertion": c["assertion"],
            "conditions": json.loads(c["conditions_json"]),
            "scope": c["scope"],
            "evidence": c["evidence"],
            "source_item_id": c["source_item_id"],
            "counterevidence": c["counterevidence"],
            "unknowns": json.loads(c["unknowns_json"]),
        }
        for c in conn.execute("SELECT * FROM claims WHERE development_id=? ORDER BY id", (row["id"],))
    ]
    versions = [
        {"at": v["at"], "change": v["change"]}
        for v in conn.execute(
            "SELECT at, change FROM development_versions WHERE development_id=? ORDER BY at, id", (row["id"],)
        )
    ]
    notes = [
        {k: n[k] for k in ("id", "body", "created_at", "updated_at")}
        for n in conn.execute(
            "SELECT * FROM notes WHERE entity_type='development' AND entity_id=? ORDER BY created_at",
            (row["id"],),
        )
    ]
    return {
        **summary,
        "factors": rank.as_list(values),
        "weights": serializer.weights,
        "claims": claims,
        "sources": _sources(conn, group.items_of(conn, row["id"])),
        "versions": versions,
        "related": serializer.summaries(related_ids(conn, row)),
        "notes": notes,
        "personal_links": _personal_links(conn, row["id"]),
        "credibility_reason": row["credibility_reason"],
        "sentiment": row["sentiment"],
        "can_undo": group.undoable(conn, row["id"]) is not None,
    }
