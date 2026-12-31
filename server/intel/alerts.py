"""Alerts (SPEC §4): stored once per dedupe key."""

import sqlite3

from server import clock, search
from server.ids import new_id


def raise_alert(
    conn: sqlite3.Connection,
    kind: str,
    title: str,
    body: str | None,
    entity_type: str | None,
    entity_id: str | None,
    dedupe_key: str,
) -> bool:
    cursor = conn.execute(
        "INSERT OR IGNORE INTO alerts(id, kind, title, body, entity_type, entity_id, created_at, dedupe_key) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (new_id("alr"), kind, title[:300], body, entity_type, entity_id, clock.now_iso(), dedupe_key),
    )
    return cursor.rowcount == 1


def shape(row: sqlite3.Row) -> dict:
    ref = None
    if row["entity_type"] and row["entity_id"]:
        ref = {
            "type": row["entity_type"],
            "id": row["entity_id"],
            "title": row["title"],
            "route": search.route_for(row["entity_type"], row["entity_id"]),
        }
    return {
        "id": row["id"],
        "kind": row["kind"],
        "title": row["title"],
        "body": row["body"],
        "ref": ref,
        "created_at": row["created_at"],
        "seen_at": row["seen_at"],
    }
