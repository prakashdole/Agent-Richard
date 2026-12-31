"""Full exports: upload to a private file, index it, preview it in batches, delete it.

The raw export is only ever in `RICHARD_DATA_DIR/imports/` (0700, files 0600). The index
holds titles, dates and fingerprints, never message text. The file goes on cancel, when
every conversation has been imported or skipped, or 30 minutes after it was last used.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

from server import clock, config, db, jobs
from server.errors import ApiError
from server.ids import new_id
from server.personal import exports, importer, parsers, redaction, store

TTL = importer.TTL
PURGE_JOB = "purge_import_upload"
BATCH = 50
logger = logging.getLogger(__name__)
BATCH_BYTES = 32 * 1024 * 1024  # raw export JSON per batch, so a preview stays quick
GONE = "This upload has expired or was closed. Upload the file again."


# --- the temporary file ------------------------------------------------------------------


def directory() -> Path:
    folder = config.load().data_dir / "imports"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder.chmod(0o700)
    return folder


def path_of(upload_id: str) -> Path:
    return directory() / f"{upload_id}.upload"


def _too_large() -> ApiError:
    return ApiError(413, "too_large", "The file is over 512 MiB.")


async def receive(request, upload_id: str) -> None:
    """Stream the request body to a new private file. Nothing goes to the database."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > exports.MAX_UPLOAD:
        raise _too_large()
    path = path_of(upload_id)
    size = 0
    try:
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > exports.MAX_UPLOAD:
                    raise _too_large()
                out.write(chunk)
        if not size:
            raise ApiError(422, "invalid", "The file is empty.")
    except BaseException:  # including a client that went away mid-upload
        path.unlink(missing_ok=True)
        raise


def sweep() -> None:
    """Delete files nothing has used for 30 minutes, whatever the database says."""
    folder = config.load().data_dir / "imports"
    if not folder.is_dir():
        return
    limit = time.time() - TTL.total_seconds() - 60
    for path in folder.iterdir():
        try:
            if path.is_file() and path.stat().st_mtime < limit:
                path.unlink()
        except FileNotFoundError:
            continue


# --- indexing ------------------------------------------------------------------------------


def _title(value) -> str:
    """The export's own title only: a title cut from a message would be message text."""
    text = " ".join(str(value or "").split())
    text = redaction.redact(text.encode("utf-8", "replace").decode("utf-8"))
    return (text[:117].rstrip() + "…" if len(text) > 120 else text) or "Untitled conversation"


def _item(conn, conversation: parsers.Conversation, member, kind, spans, title, updated) -> dict:
    digest = importer.fingerprint(conversation.turns)
    return {
        "origin": conversation.origin,
        "title": title,
        "external_id": conversation.external_id,
        "started_at": conversation.started_at,
        "updated_at": updated,
        "model": conversation.model,
        "turn_count": len(conversation.turns),
        "fingerprint": digest,
        "member": member,
        "kind": kind,
        "spans": spans,
        **importer.duplicate_of(conn, digest, conversation.origin, conversation.external_id),
    }


def _entries(value, kind: str, tz: ZoneInfo) -> list[dict]:
    """Gemini activity entries held by one record."""
    if kind == "html":
        return parsers.card_entries(value, tz)
    return [parsers.activity_entry(value)]


def scan(conn: sqlite3.Connection, path: Path) -> tuple[list[dict], list[str]]:
    """Index rows for every conversation in the file. Reads it once (Gemini twice)."""
    tz = clock.tz(conn)
    items: list[dict] = []
    warnings: list[str] = []
    unreadable = 0
    for member, shape in exports.members(path):
        activity: list[tuple] = []  # (group key, time, offset, length, prompted, kind)
        with exports.opened(path, member) as stream:
            records = exports.iter_cards(stream) if shape == "html" else exports.iter_array(stream)
            for number, (start, length, value) in enumerate(records, 1):
                if value is None:
                    warnings.append(f"Conversation number {number} is over 50 MiB and was skipped.")
                    continue
                kind = "html" if shape == "html" else "activity" if parsers.is_activity(value) else "json"
                if kind == "json":
                    conversation = None
                    if isinstance(value, dict):
                        try:
                            conversation = parsers.from_record(value)
                        except (AttributeError, TypeError, KeyError, ValueError, RecursionError):
                            conversation = None
                    if not conversation:
                        unreadable += 1
                        continue
                    updated = value.get("update_time") or value.get("updated_at")
                    items.append(
                        _item(
                            conn,
                            conversation,
                            member,
                            kind,
                            [[start, length]],
                            _title(value.get("title") or value.get("name")),
                            parsers.iso_time(updated),
                        )
                    )
                    continue
                for entry in _entries(value, kind, tz):
                    group = parsers.gemini_group_key(entry, tz)
                    activity.append((group, entry["at"] or "", start, length, entry["prompted"], kind))
        if activity:
            items += _gemini_items(conn, path, member, activity, tz, warnings)
    if unreadable:
        warnings.append(f"{unreadable} entries had no readable messages and were skipped.")
    return items, list(dict.fromkeys(warnings))


def _gemini_items(conn, path, member, activity, tz, warnings) -> list[dict]:
    """A second pass that holds only the days still being collected."""
    if any(a[4] for a in activity):
        activity = [a for a in activity if a[4]]  # the rest are events such as "Used Gemini Apps"
    remaining = Counter(a[0] for a in activity)
    group_of = {a[2]: a for a in activity}
    open_groups: dict[str, list] = {}
    items = []
    spans = [(a[2], a[3]) for a in activity]
    for start, data in exports.read_spans(path, member, spans):
        group, _, _, length, _, kind = group_of[start]
        held = open_groups.setdefault(group, [])
        held += [(start, length, e) for e in _record_entries(data, kind, tz)]
        remaining[group] -= 1
        if remaining[group]:
            continue
        held = open_groups.pop(group)
        for conversation in parsers.gemini_conversations([e for _, _, e in held], tz, warnings):
            day = group[4:] if group.startswith("day:") else (conversation.started_at or "")[:10]
            title = f"Gemini activity · {day}" if day else "Gemini activity"
            latest = max((e["at"] or "" for _, _, e in held), default="") or None
            items.append(_item(conn, conversation, member, kind, [[s, n] for s, n, _ in held], title, latest))
    return items


def _decoded(data: bytes) -> dict:
    """The record exactly as indexing saw it, so its fingerprint matches."""
    return json.loads(data.decode("utf-8", "surrogateescape"))


def _record_entries(data: bytes, kind: str, tz: ZoneInfo) -> list[dict]:
    return _entries(data.decode("utf-8", "replace") if kind == "html" else _decoded(data), kind, tz)


def index(conn: sqlite3.Connection, upload_id: str, name: str) -> dict:
    """Index a received file. On any failure the file is deleted."""
    path = path_of(upload_id)
    try:
        items, warnings = scan(conn, path)
        if not items:
            raise ApiError(422, "invalid", "No conversations were found in that file.")
    except exports.ExportError as error:
        path.unlink(missing_ok=True)
        raise ApiError(422, "invalid", str(error)) from None
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    seen: set[str] = set()
    for item in items:  # the same conversation twice in one file
        if item["fingerprint"] in seen:
            item.update(status="duplicate", existing_id=None)
        seen.add(item["fingerprint"])
    origin = Counter(i["origin"] for i in items).most_common(1)[0][0]
    file_name = redaction.redact(PurePosixPath(name.replace("\\", "/")).name)[:255] or "export"
    now = clock.now()
    conn.execute(
        "INSERT INTO import_uploads(id, file_name, origin, warnings_json, created_at, expires_at) "
        "VALUES (?,?,?,?,?,?)",
        (upload_id, file_name, origin, store.dumps(warnings), clock.iso(now), clock.iso(now + TTL)),
    )
    conn.executemany(
        "INSERT INTO import_upload_items(upload_id, key, origin, title, external_id, started_at, updated_at, "
        "model, turn_count, fingerprint, status, existing_id, member, kind, spans_json) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                upload_id,
                f"k{number}",
                i["origin"],
                i["title"],
                i["external_id"],
                i["started_at"],
                i["updated_at"],
                i["model"],
                i["turn_count"],
                i["fingerprint"],
                i["status"],
                i["existing_id"],
                i["member"],
                i["kind"],
                store.dumps(i["spans"]),
            )
            for number, i in enumerate(items, 1)
        ],
    )
    jobs.enqueue(
        conn, PURGE_JOB, {}, dedupe_key=f"{PURGE_JOB}:{upload_id}", delay_seconds=TTL.total_seconds() + 1
    )
    return view(conn, upload_id)


# --- reading the index -----------------------------------------------------------------------


def _require(conn: sqlite3.Connection, upload_id: str) -> sqlite3.Row:
    """A live upload. Using it gives it another 30 minutes."""
    purge(conn)
    row = conn.execute("SELECT * FROM import_uploads WHERE id=?", (upload_id,)).fetchone()
    if not row or not path_of(row["id"]).is_file():
        raise ApiError(404, "not_found", GONE)
    conn.execute(
        "UPDATE import_uploads SET expires_at=? WHERE id=?", (clock.iso(clock.now() + TTL), upload_id)
    )
    os.utime(path_of(upload_id))
    conn.commit()  # no write lock while a large batch is read and analysed
    return conn.execute("SELECT * FROM import_uploads WHERE id=?", (upload_id,)).fetchone()


def _filters(conn, upload_id: str, start: str | None, end: str | None) -> tuple[list[str], list]:
    where, args = ["upload_id=?"], [upload_id]
    low, high = store.utc_range(conn, start, end)
    if low:
        where.append("started_at >= ?")
        args.append(low)
    if high:
        where.append("started_at < ?")
        args.append(high)
    return where, args


def view(
    conn: sqlite3.Connection,
    upload_id: str,
    *,
    q: str | None = None,
    start: str | None = None,
    end: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    upload = _require(conn, upload_id)
    counts = Counter(
        dict(
            conn.execute(
                "SELECT status, count(*) FROM import_upload_items WHERE upload_id=? GROUP BY status",
                (upload_id,),
            ).fetchall()
        )
    )
    where, args = _filters(conn, upload_id, start, end)
    if q:
        where.append("instr(lower(title), lower(?)) > 0")
        args.append(q)
    if status:
        where.append("status=?")
        args.append(status)
    clause = " AND ".join(where)
    matched = conn.execute(f"SELECT count(*) FROM import_upload_items WHERE {clause}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM import_upload_items WHERE {clause} "
        "ORDER BY COALESCE(started_at, '') DESC, rowid LIMIT ? OFFSET ?",
        [*args, limit, offset],
    ).fetchall()
    return {
        "index_id": upload_id,
        "expires_at": upload["expires_at"],
        "file_name": upload["file_name"],
        "origin": upload["origin"],
        "total": sum(counts.values()),
        "new": counts["new"],
        "duplicates": counts["duplicate"],
        "revisions": counts["revision"],
        "matched": matched,
        "next_cursor": f"o{offset + len(rows)}" if offset + len(rows) < matched else None,
        "conversations": [
            {
                "key": r["key"],
                "title": r["title"],
                "started_at": r["started_at"],
                "updated_at": r["updated_at"],
                "model": r["model"],
                "turn_count": r["turn_count"],
                "duplicate": {"status": r["status"], "existing_id": r["existing_id"]},
                "state": r["state"],
            }
            for r in rows
        ],
        "warnings": store.loads(upload["warnings_json"], []),
    }


# --- batch preview --------------------------------------------------------------------------


def _load(conn, upload_id: str, rows: list[sqlite3.Row]) -> Iterator[parsers.Conversation]:
    """Read and parse the chosen conversations, one forward pass per file in the zip."""
    tz = clock.tz(conn)
    path = path_of(upload_id)
    by_member: dict[str | None, list[sqlite3.Row]] = {}
    for row in rows:
        by_member.setdefault(row["member"], []).append(row)
    for member, chosen in by_member.items():
        owners = {span[0]: row["key"] for row in chosen for span in store.loads(row["spans_json"], [])}
        spans = [tuple(span) for row in chosen for span in store.loads(row["spans_json"], [])]
        kinds = {row["key"]: row["kind"] for row in chosen}
        parts: dict[str, list] = {row["key"]: [] for row in chosen}
        for start, data in exports.read_spans(path, member, spans):
            key = owners[start]
            if kinds[key] == "json":
                parts[key] = [parsers.from_record(_decoded(data))]
            else:
                parts[key] += _record_entries(data, kinds[key], tz)
        for row in chosen:
            found = parts[row["key"]]
            if row["kind"] != "json":
                found = parsers.gemini_conversations(found, tz, [])
            for conversation in found[:1]:
                if conversation:
                    conversation.key = row["key"]
                    yield conversation


def preview_batch(
    conn: sqlite3.Connection,
    upload_id: str,
    *,
    keys: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    skip_duplicates: bool = True,
) -> dict:
    """An ImportPreview of at most 50 matching conversations, oldest first so history builds up."""
    upload = _require(conn, upload_id)
    where, args = _filters(conn, upload_id, start, end)
    if keys is None:
        where.append("state='pending'")
    else:
        where.append("key IN (SELECT value FROM json_each(?))")
        args.append(store.dumps(keys))
    rows = conn.execute(
        f"SELECT * FROM import_upload_items WHERE {' AND '.join(where)} "
        "ORDER BY COALESCE(started_at, '9999'), rowid",
        args,
    ).fetchall()
    candidates, skipped = [], []
    for row in rows:
        now = importer.duplicate_of(conn, row["fingerprint"], row["origin"], row["external_id"])
        repeated = row["status"] == "duplicate" and row["existing_id"] is None  # twice in this file
        if skip_duplicates and (now["status"] == "duplicate" or repeated):
            skipped.append(row["key"])
        else:
            candidates.append(row)
    chosen, size, turns = [], 0, 0
    for row in candidates[:BATCH]:
        size += sum(length for _, length in store.loads(row["spans_json"], []))
        turns += row["turn_count"]
        if chosen and (size > BATCH_BYTES or turns > parsers.MAX_TURNS):
            break
        chosen.append(row)
    try:
        conversations = list(_load(conn, upload_id, chosen))
    except (exports.ExportError, ValueError):
        raise ApiError(
            422, "invalid", "The uploaded file could not be read again. Upload it once more."
        ) from None
    shown = importer.build_preview(
        conn, conversations, store.loads(upload["warnings_json"], []), upload_id=upload_id
    )
    _mark(conn, upload_id, {key: "skipped" for key in skipped})
    closed = close_if_done(conn, upload_id)
    return {
        **shown,
        "index_id": upload_id,
        "matched": len(candidates),
        "remaining": len(candidates) - len(chosen),
        "skipped_duplicates": len(skipped),
        "index_closed": closed,
    }


# --- finishing --------------------------------------------------------------------------------


def _mark(conn: sqlite3.Connection, upload_id: str, states: dict[str, str]) -> None:
    conn.executemany(
        "UPDATE import_upload_items SET state=? WHERE upload_id=? AND key=? AND state != 'imported'",
        [(state, upload_id, key) for key, state in states.items()],
    )


def close_if_done(conn: sqlite3.Connection, upload_id: str) -> bool:
    """Delete the upload once nothing in it is still pending."""
    pending = conn.execute(
        "SELECT 1 FROM import_upload_items WHERE upload_id=? AND state='pending' LIMIT 1", (upload_id,)
    ).fetchone()
    if pending:
        return False
    conn.execute("DELETE FROM import_uploads WHERE id=?", (upload_id,))
    path_of(upload_id).unlink(missing_ok=True)
    return True


def confirmed(conn: sqlite3.Connection, upload_id: str, states: dict[str, str]) -> None:
    """Called by confirm: `states` maps index keys to imported or skipped."""
    if conn.execute("SELECT 1 FROM import_uploads WHERE id=?", (upload_id,)).fetchone():
        _mark(conn, upload_id, states)
        conn.execute(
            "UPDATE import_uploads SET expires_at=? WHERE id=?", (clock.iso(clock.now() + TTL), upload_id)
        )
        close_if_done(conn, upload_id)


def _delete(conn: sqlite3.Connection, upload_id: str) -> int:
    conn.execute("DELETE FROM import_previews WHERE upload_id=?", (upload_id,))
    removed = conn.execute("DELETE FROM import_uploads WHERE id=?", (upload_id,)).rowcount
    if removed:
        path_of(upload_id).unlink(missing_ok=True)
    return removed


def cancel(conn: sqlite3.Connection, upload_id: str) -> dict:
    return {"cancelled": bool(_delete(conn, upload_id))}


def delete_all(conn: sqlite3.Connection) -> int:
    return sum(_delete(conn, r[0]) for r in conn.execute("SELECT id FROM import_uploads").fetchall())


def purge(conn: sqlite3.Connection) -> int:
    """Remove expired previews and uploads. Returns how many database rows' owners went."""
    removed = importer.purge_expired(conn)
    stamp = clock.now_iso()
    for row in conn.execute("SELECT id FROM import_uploads WHERE expires_at <= ?", (stamp,)).fetchall():
        removed += _delete(conn, row[0])
    sweep()
    return removed


def purge_job(conn: sqlite3.Connection, payload: dict, job) -> dict:
    removed = purge(conn)
    later = conn.execute("SELECT min(expires_at) FROM import_uploads").fetchone()[0]
    if later:  # an upload was used since this job was queued
        wait = (clock.parse(later) - clock.now()).total_seconds() + 1
        jobs.enqueue(conn, PURGE_JOB, {}, dedupe_key=f"{PURGE_JOB}:{later}", delay_seconds=wait)
    return {"removed": removed}


def startup() -> None:
    """Nothing expired survives a restart."""
    for workspace in db.WORKSPACES:
        if workspace != "owner" and not db.path_for(workspace).exists():
            continue
        try:
            conn = db.connect(workspace)
            try:
                purge(conn)
                conn.commit()
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as error:  # the next request purges again
            logger.error("Import clean-up at startup failed: %s", type(error).__name__)


def new_upload_id() -> str:
    return new_id("idx")
