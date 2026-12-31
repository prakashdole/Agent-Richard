"""The personal resource library. Links are stored, never fetched."""

from __future__ import annotations

import sqlite3
from urllib.parse import urlsplit

from server import clock, net, search
from server.errors import ApiError
from server.ids import new_id
from server.personal import activities, knowledge, store


def _check_url(url: str | None) -> str | None:
    if not url or not url.strip():
        return None
    url = url.strip()
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        parts, host = None, ""
    if not parts or parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
        raise ApiError(422, "invalid", "Use a plain web link.", fields={"url": "Not a web link."})
    if net.BLOCKED_HOSTS.search(host):
        raise ApiError(422, "invalid", "That source is excluded from Richard.", fields={"url": "Excluded."})
    return url


def auto_concepts(
    conn: sqlite3.Connection, title: str, annotations: str | None, url: str | None
) -> list[str]:
    path = urlsplit(url).path if url else ""
    return store.matcher_for(conn).match(f"{title}\n{annotations or ''}\n{path}")


def index(conn: sqlite3.Connection, resource_id: str) -> None:
    row = conn.execute("SELECT * FROM resources WHERE id=?", (resource_id,)).fetchone()
    body = "\n".join(str(row[k] or "") for k in ("annotations", "author", "url"))
    search.upsert(
        conn,
        "resource",
        resource_id,
        row["title"],
        body,
        [row["kind"], *store.loads(row["tags_json"], []), *store.loads(row["auto_tags_json"], [])],
        store.day_of(conn, row["saved_at"]),
        search.route_for("resource", resource_id),
    )


def shape(conn: sqlite3.Connection, row: sqlite3.Row, concepts: dict) -> dict:
    history = conn.execute(
        "SELECT at, status FROM resource_reads WHERE resource_id=? ORDER BY at, rowid", (row["id"],)
    )
    return {
        "id": row["id"],
        "kind": row["kind"],
        "title": row["title"],
        "url": row["url"],
        "author": row["author"],
        "saved_at": row["saved_at"],
        "read_status": row["read_status"],
        "read_at": row["read_at"],
        "annotations": row["annotations"],
        "tags": store.loads(row["tags_json"], []),
        "auto_tags": store.loads(row["auto_tags_json"], []),
        "concepts": store.concept_refs(conn, store.loads(row["concepts_json"], []), concepts),
        "progress": row["progress"],
        "development_id": row["development_id"],
        "conversation_id": row["conversation_id"],
        "read_history": [dict(h) for h in history],
    }


def get(conn: sqlite3.Connection, resource_id: str) -> dict:
    row = conn.execute("SELECT * FROM resources WHERE id=?", (resource_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "No such library item.")
    return shape(conn, row, store.concept_map(conn))


def listing(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    kind: str | None = None,
    read_status: str | None = None,
    tag: str | None = None,
    topic: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    where, args = ["1"], []
    for column, value in (("kind", kind), ("read_status", read_status)):
        if value:
            where.append(f"{column}=?")
            args.append(value)
    if q:
        where.append(
            "(title LIKE ? OR COALESCE(annotations,'') LIKE ? OR COALESCE(author,'') LIKE ? "
            "OR COALESCE(url,'') LIKE ?)"
        )
        args += [f"%{q}%"] * 4
    if tag:
        where.append(
            "(EXISTS (SELECT 1 FROM json_each(resources.tags_json) j WHERE j.value=?) OR "
            "EXISTS (SELECT 1 FROM json_each(resources.auto_tags_json) j WHERE j.value=?))"
        )
        args += [tag, tag]
    if topic:
        where.append("EXISTS (SELECT 1 FROM json_each(resources.concepts_json) j WHERE j.value=?)")
        args.append(topic)
    low, high = store.utc_range(conn, start, end)
    if low:
        where.append("saved_at >= ?")
        args.append(low)
    if high:
        where.append("saved_at < ?")
        args.append(high)
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT count(*) FROM resources WHERE {clause}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM resources WHERE {clause} ORDER BY saved_at DESC, id DESC LIMIT ? OFFSET ?",
        [*args, limit, offset],
    ).fetchall()
    concepts = store.concept_map(conn)
    return [shape(conn, r, concepts) for r in rows], total


def _read_event(conn: sqlite3.Connection, resource_id: str, status: str) -> None:
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO resource_reads(id, resource_id, status, at) VALUES (?,?,?,?)",
        (new_id("red"), resource_id, status, now),
    )
    conn.execute(
        "UPDATE resources SET read_status=?, read_at=? WHERE id=?",
        (status, now if status == "read" else None, resource_id),
    )
    if status == "read":
        row = conn.execute("SELECT title, concepts_json FROM resources WHERE id=?", (resource_id,)).fetchone()
        activities.add(
            conn,
            kind="studied",
            title=f"Read: {row['title']}",
            day=store.today(conn),
            concepts=store.loads(row["concepts_json"], []),
            source="resource",
            source_ref=f"resource:{resource_id}",
            auto_key=f"resource:{resource_id}:read",
        )


def create(conn: sqlite3.Connection, body: dict) -> dict:
    url = _check_url(body.get("url"))
    title, author = " ".join((body.get("title") or "").split()), body.get("author")
    development_id, conversation_id = body.get("development_id"), body.get("conversation_id")
    if development_id:
        existing = conn.execute(
            "SELECT id FROM resources WHERE development_id=?", (development_id,)
        ).fetchone()
        if existing:  # saving a development twice keeps one library item
            return get(conn, existing[0])
        development = conn.execute(
            "SELECT title, primary_url FROM developments WHERE id=?", (development_id,)
        ).fetchone()
        if not development:
            raise ApiError(404, "not_found", "That development no longer exists.")
        title = title or development["title"]
        url = url or development["primary_url"]
    if conversation_id:
        talk = conn.execute("SELECT title FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        if not talk:
            raise ApiError(404, "not_found", "That conversation no longer exists.")
        title = title or talk["title"]
    if not title and url:
        parts = urlsplit(url)
        title = f"{parts.hostname}{parts.path}".rstrip("/")
    if not title:
        raise ApiError(422, "invalid", "Give it a title or a link.", fields={"title": "Required."})
    resource_id, now = new_id("res"), clock.now_iso()
    slugs = auto_concepts(conn, title, body.get("annotations"), url)
    conn.execute(
        "INSERT INTO resources(id, kind, title, url, author, saved_at, read_status, annotations, tags_json, "
        "auto_tags_json, concepts_json, progress, development_id, conversation_id, updated_at) "
        "VALUES (?,?,?,?,?,?,'unread',?,?,?,?,?,?,?,?)",
        (
            resource_id,
            body["kind"],
            title[:300],
            url,
            author,
            now,
            body.get("annotations"),
            store.dumps(_tags(body.get("tags") or [])),
            store.dumps(slugs),
            store.dumps(slugs),
            body.get("progress"),
            development_id,
            conversation_id,
            now,
        ),
    )
    if body.get("read_status", "unread") != "unread":
        _read_event(conn, resource_id, body["read_status"])
    index(conn, resource_id)
    knowledge.recompute(conn)
    return get(conn, resource_id)


def _tags(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip()[:40] for v in values if v.strip()))


def update(conn: sqlite3.Connection, resource_id: str, patch: dict) -> dict:
    row = conn.execute("SELECT * FROM resources WHERE id=?", (resource_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "No such library item.")
    columns: dict = {}
    for key, value in patch.items():
        if key == "read_status" or (key in ("kind", "title") and value is None):
            continue
        if key == "url":
            columns[key] = _check_url(value)
        elif key == "tags":
            columns["tags_json"] = store.dumps(_tags(value or []))
        elif key != "auto_tags":
            columns[key] = value
    rejected = store.loads(row["rejected_tags_json"], [])
    current = store.loads(row["auto_tags_json"], [])
    if "auto_tags" in patch:
        known = store.concept_map(conn)
        current = [s for s in dict.fromkeys(patch["auto_tags"] or []) if s in known]
        dropped = [s for s in store.loads(row["auto_tags_json"], []) if s not in current]
        rejected = [s for s in dict.fromkeys([*rejected, *dropped]) if s not in current]
    elif {"title", "annotations", "url"} & set(columns):
        found = auto_concepts(
            conn,
            columns.get("title", row["title"]),
            columns.get("annotations", row["annotations"]),
            columns.get("url", row["url"]),
        )
        current = [s for s in dict.fromkeys([*current, *found]) if s not in rejected]
    columns.update(
        auto_tags_json=store.dumps(current),
        concepts_json=store.dumps(current),
        rejected_tags_json=store.dumps(rejected),
        updated_at=clock.now_iso(),
    )
    sets = ", ".join(f"{name}=?" for name in columns)
    conn.execute(f"UPDATE resources SET {sets} WHERE id=?", (*columns.values(), resource_id))
    status = patch.get("read_status")
    if status and status != row["read_status"]:
        _read_event(conn, resource_id, status)
        if status == "unread":
            activities.remove(conn, "auto_key=? AND owner_edited=0", (f"resource:{resource_id}:read",))
    index(conn, resource_id)
    knowledge.recompute(conn)
    return get(conn, resource_id)


def delete_rows(conn: sqlite3.Connection, resource_id: str) -> dict[str, int]:
    search.delete(conn, "resource", resource_id)
    return {
        "activities": activities.remove(conn, "source_ref=?", (f"resource:{resource_id}",)),
        "evidence": conn.execute(
            "DELETE FROM evidence WHERE source_type='resource' AND source_id=?", (resource_id,)
        ).rowcount,
        "resource_reads": conn.execute(
            "DELETE FROM resource_reads WHERE resource_id=?", (resource_id,)
        ).rowcount,
        "resources": conn.execute("DELETE FROM resources WHERE id=?", (resource_id,)).rowcount,
    }


def delete(conn: sqlite3.Connection, resource_id: str) -> dict:
    if not conn.execute("SELECT 1 FROM resources WHERE id=?", (resource_id,)).fetchone():
        raise ApiError(404, "not_found", "No such library item.")
    affected = delete_rows(conn, resource_id)
    knowledge.recompute(conn)
    return {"deleted": True, "affected": affected}
