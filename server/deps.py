"""FastAPI dependencies shared by every router.

`get_conn` commits on success and rolls back on error. The guard middleware in
server.app commits the same connection before the response leaves the process, so a
client never reads stale data right after a write.
"""

import sqlite3
from collections.abc import Iterator

from fastapi import Depends, Request

from server import db, settings_store
from server.errors import ApiError

CONNS = "richard.conns"


def workspace_of(request: Request) -> str:
    value = request.headers.get("x-richard-workspace", "owner").strip().lower() or "owner"
    if value not in db.WORKSPACES:
        raise ApiError(400, "bad_workspace", "The workspace header must be owner or sample.")
    return value


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    conn = db.connect(workspace_of(request))
    request.scope.setdefault(CONNS, []).append(conn)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_settings(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return settings_store.get(conn)


def offset_of(cursor: str | None) -> int:
    """Cursors are opaque to clients; today they carry the row offset."""
    if not cursor:
        return 0
    if not cursor.startswith("o") or not cursor[1:].isdigit() or len(cursor) > 12:
        raise ApiError(422, "invalid", "The page cursor is not valid.")
    return int(cursor[1:])


def page(items: list, total: int, offset: int) -> dict:
    end = offset + len(items)
    return {"items": items, "next_cursor": f"o{end}" if items and end < total else None, "total": total}
