"""Universal search over one FTS5 index. Writers call upsert/delete; nothing here commits."""

import re
import sqlite3
from collections.abc import Iterable

from server import clock

ENTITY_ROUTES = {
    "development": "/ai/d/{}",
    "model": "/ai/models/{}",
    "paper": "/ai/papers/{}",
    "capability": "/ai/capabilities",
    "technology": "/ai/radar/{}",
    "repo": "/ai/github/{}",
    "release": "/ai/compute",
    "company": "/ai/companies/{}",
    "benchmark": "/ai/benchmarks",
    "watchlist": "/ai/watchlists",
    "source": "/settings",
    "price": "/ai/pricing",
    "conversation": "/me/conversations/{}",
    "activity": "/me/activity",
    "project": "/me/projects/{}",
    "experiment": "/me/experiments/{}",
    "resource": "/me/library",
    "concept": "/me/knowledge/{}",
    "finding": "/me/conversations",
}


def route_for(entity_type: str, entity_id: str) -> str:
    template = ENTITY_ROUTES.get(entity_type, "/")
    return template.format(entity_id) if "{}" in template else template


def upsert(
    conn: sqlite3.Connection,
    entity_type: str,
    entity_id: str,
    title: str,
    body: str | None,
    tags: str | Iterable[str] | None,
    day: str | None,
    route: str,
) -> None:
    text_tags = tags if isinstance(tags, str) else " ".join(tags or [])
    values = (entity_type, entity_id, title or "", body or "", text_tags, day, route)
    row = conn.execute(
        "SELECT rowid_ref FROM search_map WHERE entity_type=? AND entity_id=?", (entity_type, entity_id)
    ).fetchone()
    if row:
        conn.execute("DELETE FROM search_index WHERE rowid=?", (row[0],))
    cursor = conn.execute(
        "INSERT INTO search_index(entity_type, entity_id, title, body, tags, day, route) "
        "VALUES (?,?,?,?,?,?,?)",
        values,
    )
    conn.execute(
        "INSERT INTO search_map(entity_type, entity_id, rowid_ref) VALUES (?,?,?) "
        "ON CONFLICT(entity_type, entity_id) DO UPDATE SET rowid_ref=excluded.rowid_ref",
        (entity_type, entity_id, cursor.lastrowid),
    )


def delete(conn: sqlite3.Connection, entity_type: str, entity_id: str) -> None:
    row = conn.execute(
        "SELECT rowid_ref FROM search_map WHERE entity_type=? AND entity_id=?", (entity_type, entity_id)
    ).fetchone()
    if row:
        conn.execute("DELETE FROM search_index WHERE rowid=?", (row[0],))
        conn.execute("DELETE FROM search_map WHERE entity_type=? AND entity_id=?", (entity_type, entity_id))


def match_expression(text: str) -> str | None:
    """Turn any typed text into a safe FTS5 query: every word quoted, last one a prefix."""
    words = re.findall(r"[^\W_]+", text or "", flags=re.UNICODE)[:12]
    if not words:
        return None
    return " ".join(f'"{word}"' for word in words[:-1]) + f' "{words[-1]}"*'


def query(
    conn: sqlite3.Connection,
    text: str,
    *,
    types: list[str] | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    include_hidden: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    expression = match_expression(text)
    if expression is None:
        return [], 0
    where = ["search_index MATCH ?"]
    params: list = [expression]
    if types:
        where.append(f"entity_type IN ({','.join('?' * len(types))})")
        params += types
    # `day` is the owner's calendar day, so a datetime is turned into one too.
    for operator, value in ((">=", date_from), ("<=", date_to)):
        if day := clock.day_of(value, clock.tz(conn)):
            where.append(f"day {operator} ?")
            params.append(day)
    if not include_hidden:
        where.append(
            "NOT EXISTS (SELECT 1 FROM marks m WHERE m.entity_type=search_index.entity_type "
            "AND m.entity_id=search_index.entity_id AND m.hidden=1)"
        )
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT count(*) FROM search_index WHERE {clause}", params).fetchone()[0]
    rows = conn.execute(
        "SELECT entity_type, entity_id, title, snippet(search_index, 3, '', '', '…', 18) AS snippet, "
        f"day, route FROM search_index WHERE {clause} "
        "ORDER BY bm25(search_index, 0.0, 0.0, 6.0, 1.0, 2.0), day DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return [dict(row) for row in rows], total
