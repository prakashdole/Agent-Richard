"""Platform endpoints (CONTRACT §9, worker B · system)."""

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from server import clock, config, jobs, search, settings_store, usage
from server.deps import get_conn, offset_of, page, workspace_of
from server.errors import not_found
from server.ids import new_id
from server.intel import alerts, datacontrol, home, sources
from server.intel import shapes as s
from server.providers import fireworks, x_billing

router = APIRouter(tags=["system"])
VISIT_GRACE_SECONDS = 300


@router.get("/health", response_model=s.Health)
def health(request: Request, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    conn.execute("SELECT 1").fetchone()
    settings = config.load()
    return {
        "status": "ok",
        "version": request.app.version,
        "workspace": workspace_of(request),
        "offline": settings.offline,
        "background": settings.background,
        "now": clock.now_iso(),
        "database": "ok",
    }


def _state(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM app_state WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def _set_state(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    conn.execute(
        "INSERT INTO app_state(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


@router.post("/visit", response_model=s.Visit)
def visit(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    """Rotate the visit timestamps once per app open. A reload within 5 minutes does not count."""
    now = clock.now()
    last = clock.parse(_state(conn, "last_visit_at"))
    previous = _state(conn, "previous_visit_at")
    if last and 0 <= (now - last).total_seconds() < VISIT_GRACE_SECONDS:
        return {"previous_visit_at": previous, "visit_at": clock.iso(last)}
    previous = clock.iso(last) if last else None
    _set_state(conn, "previous_visit_at", previous)
    _set_state(conn, "last_visit_at", clock.iso(now))
    return {"previous_visit_at": previous, "visit_at": clock.iso(now)}


# --- settings ---------------------------------------------------------------------


@router.get("/settings", response_model=s.Settings, response_model_by_alias=True)
def read_settings(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return settings_store.get(conn)


@router.patch("/settings", response_model=s.Settings, response_model_by_alias=True)
def patch_settings(patch: dict, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    result = settings_store.update(conn, patch)
    if {"ranking_weights", "followed_topics", "interests", "used_models", "used_providers"} & set(patch):
        jobs.enqueue(conn, "rescore", dedupe_key="rescore")
    return result


# --- search -----------------------------------------------------------------------


@router.get("/search", response_model=s.Page[s.SearchHit])
def universal_search(
    q: str = Query("", max_length=300),
    types: str | None = Query(None, max_length=300),
    date_from: str | None = Query(None, alias="from", max_length=30),
    date_to: str | None = Query(None, alias="to", max_length=30),
    include_hidden: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    wanted = [t for t in (types or "").split(",") if t] or None
    hits, total = search.query(
        conn,
        q,
        types=wanted,
        date_from=date_from,
        date_to=date_to,
        include_hidden=include_hidden,
        limit=limit,
        offset=offset,
    )
    return page(hits, total, offset)


# --- marks and notes --------------------------------------------------------------


def read_marks(conn: sqlite3.Connection, entity_type: str, entity_id: str) -> dict:
    row = conn.execute(
        "SELECT saved, seen_at, explored_at, hidden FROM marks WHERE entity_type=? AND entity_id=?",
        (entity_type, entity_id),
    ).fetchone()
    if not row:
        return {"saved": False, "seen_at": None, "explored_at": None, "hidden": False}
    return {
        "saved": bool(row["saved"]),
        "seen_at": row["seen_at"],
        "explored_at": row["explored_at"],
        "hidden": bool(row["hidden"]),
    }


@router.post("/marks", response_model=s.Marks)
def set_marks(body: s.MarkRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    marks = read_marks(conn, body.entity_type, body.entity_id)
    now = clock.now_iso()
    if body.saved is not None:
        marks["saved"] = body.saved
    if body.hidden is not None:
        marks["hidden"] = body.hidden
    if body.explored is not None:
        marks["explored_at"] = (marks["explored_at"] or now) if body.explored else None
        if body.explored:
            marks["seen_at"] = marks["seen_at"] or now
    if body.seen is not None:
        marks["seen_at"] = (marks["seen_at"] or now) if body.seen else None
    conn.execute(
        "INSERT INTO marks(entity_type, entity_id, saved, seen_at, explored_at, hidden, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(entity_type, entity_id) DO UPDATE SET saved=excluded.saved, "
        "seen_at=excluded.seen_at, explored_at=excluded.explored_at, hidden=excluded.hidden, "
        "updated_at=excluded.updated_at",
        (
            body.entity_type,
            body.entity_id,
            int(marks["saved"]),
            marks["seen_at"],
            marks["explored_at"],
            int(marks["hidden"]),
            now,
        ),
    )
    return marks


def _index_note(conn: sqlite3.Connection, note: dict) -> None:
    search.upsert(
        conn,
        "note",
        note["id"],
        "Note",
        note["body"],
        note["entity_type"],
        clock.local_day(clock.parse(note["updated_at"]), clock.tz(conn)),
        search.route_for(note["entity_type"], note["entity_id"]),
    )


@router.get("/notes", response_model=s.Page[s.Note])
def list_notes(
    entity_type: str | None = None,
    entity_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    where, params = [], []
    if entity_type:
        where.append("entity_type=?")
        params.append(entity_type)
    if entity_id:
        where.append("entity_id=?")
        params.append(entity_id)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    offset = offset_of(cursor)
    total = conn.execute(f"SELECT count(*) FROM notes {clause}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM notes {clause} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    return page([dict(row) for row in rows], total, offset)


def add_note(conn: sqlite3.Connection, entity_type: str, entity_id: str, body: str) -> dict:
    now = clock.now_iso()
    note = {
        "id": new_id("note"),
        "entity_type": entity_type,
        "entity_id": entity_id,
        "body": body,
        "created_at": now,
        "updated_at": now,
    }
    conn.execute(
        "INSERT INTO notes(id, entity_type, entity_id, body, created_at, updated_at) "
        "VALUES (:id, :entity_type, :entity_id, :body, :created_at, :updated_at)",
        note,
    )
    _index_note(conn, note)
    return note


@router.post("/notes", response_model=s.Note, status_code=201)
def create_note(body: s.NoteCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return add_note(conn, body.entity_type, body.entity_id, body.body)


@router.patch("/notes/{note_id}", response_model=s.Note)
def update_note(note_id: str, body: s.NotePatch, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    cursor = conn.execute(
        "UPDATE notes SET body=?, updated_at=? WHERE id=?", (body.body, clock.now_iso(), note_id)
    )
    if not cursor.rowcount:
        raise not_found("Note")
    note = dict(conn.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone())
    _index_note(conn, note)
    return note


@router.delete("/notes/{note_id}", response_model=s.Deleted)
def delete_note(note_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if not conn.execute("DELETE FROM notes WHERE id=?", (note_id,)).rowcount:
        raise not_found("Note")
    search.delete(conn, "note", note_id)
    return {"deleted": True}


# --- jobs ---------------------------------------------------------------------------


@router.get("/jobs", response_model=s.Page[s.Job])
def list_jobs(
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    total = conn.execute("SELECT count(*) FROM jobs").fetchone()[0]
    rows = conn.execute(
        "SELECT * FROM jobs ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?", (limit, offset)
    )
    return page([jobs.shape(row) for row in rows], total, offset)


@router.get("/jobs/{job_id}", response_model=s.Job)
def read_job(job_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    job = jobs.get(conn, job_id)
    if not job:
        raise not_found("Job")
    return job


@router.post("/jobs/{job_id}/cancel", response_model=s.Job)
def cancel_job(job_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return jobs.cancel(conn, job_id)


# --- alerts -------------------------------------------------------------------------


@router.get("/alerts", response_model=s.Page[s.Alert])
def list_alerts(
    unseen: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    clause = "WHERE seen_at IS NULL" if unseen else ""
    total = conn.execute(f"SELECT count(*) FROM alerts {clause}").fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM alerts {clause} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?", (limit, offset)
    ).fetchall()
    return page([alerts.shape(row) for row in rows], total, offset)


@router.post("/alerts/seen", response_model=s.SeenCount)
def see_all_alerts(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    cursor = conn.execute("UPDATE alerts SET seen_at=? WHERE seen_at IS NULL", (clock.now_iso(),))
    return {"seen": cursor.rowcount}


@router.post("/alerts/{alert_id}/seen", response_model=s.Alert)
def see_alert(alert_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    conn.execute("UPDATE alerts SET seen_at=coalesce(seen_at, ?) WHERE id=?", (clock.now_iso(), alert_id))
    row = conn.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
    if not row:
        raise not_found("Alert")
    return alerts.shape(row)


# --- today and briefings ---------------------------------------------------------------


@router.get("/home", response_model=s.Home, response_model_by_alias=True)
def today(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return home.home(conn)


@router.get("/briefing", response_model=s.Briefing, response_model_by_alias=True)
def briefing(
    period: Literal["day", "week", "month"] = "day", conn: sqlite3.Connection = Depends(get_conn)
) -> dict:
    return home.briefing(conn, period)


# --- sources ---------------------------------------------------------------------------


@router.get("/sources", response_model=s.Page[s.SourceStatus])
def list_sources(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    items = sources.listing(conn)
    return page(items, len(items), 0)


@router.patch("/sources/{source_id}", response_model=s.SourceStatus)
def patch_source(source_id: str, body: s.SourcePatch, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return sources.update(conn, source_id, body.model_dump(exclude_none=True))


@router.post("/sources/{source_id}/refresh", response_model=s.JobAccepted, status_code=202)
def refresh_source(source_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {"job_id": sources.refresh_one(conn, source_id)}


@router.post("/refresh", response_model=s.JobAccepted, status_code=202)
def refresh_everything(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {"job_id": sources.refresh_all(conn)}


@router.get("/usage", response_model=s.Usage)
def api_usage(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return usage.report(conn, {"fireworks": fireworks.setup().cap, "x": x_billing.setup().cap})


# --- data control ----------------------------------------------------------------------


@router.get("/export", response_model=s.ExportDocument)
def export_data(response: Response, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    name = f"richard-export-{clock.now().date().isoformat()}.json"
    response.headers["content-disposition"] = f'attachment; filename="{name}"'
    return datacontrol.export(conn)


@router.post("/export", response_model=s.Archive)
def export_encrypted(body: s.ExportRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return datacontrol.encrypt(conn, body.passphrase)


@router.post("/restore", response_model=s.Affected)
def restore_data(body: s.RestoreRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    restored = datacontrol.restore(conn, body.archive.model_dump(), body.passphrase, body.confirm)
    return {"affected": restored}


@router.post("/delete", response_model=s.Affected)
def delete_data(body: s.DeleteRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    affected = datacontrol.delete(conn, body.scope, body.confirm)
    conn.commit()
    # Flush the write-ahead log so deleted rows do not stay in the -wal file.
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return {"affected": affected}
