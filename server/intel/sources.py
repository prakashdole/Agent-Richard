"""Source connection status (SPEC §4): what is configured, when it last worked, what failed."""

import json
import sqlite3
from datetime import timedelta

from server import clock, db, jobs, settings_store
from server.errors import ApiError, not_found
from server.intel import pipeline, registry
from server.providers import x_billing


def _running(conn: sqlite3.Connection) -> set[str]:
    out = set()
    for row in conn.execute(
        "SELECT kind, payload_json, progress FROM jobs WHERE state='running' "
        "AND kind IN ('refresh_source','refresh_all')"
    ):
        if row["kind"] == "refresh_source":
            out.add(json.loads(row["payload_json"]).get("source_id"))
        elif row["progress"]:
            name = row["progress"].split(" ", 1)[-1]
            found = conn.execute("SELECT id FROM sources WHERE name=?", (name,)).fetchone()
            if found:
                out.add(found[0])
    return out


def state_of(row: sqlite3.Row, configured: bool, running: bool, interval: int, blocked: bool = False) -> str:
    if row["adapter"] == "manual":
        return "ok" if row["item_count"] else "never_run"
    if not configured:
        return "not_configured"
    if not row["enabled"]:
        return "disabled"
    if running:
        return "running"
    if blocked:
        return "blocked"
    if row["last_error_code"]:
        return "failing"
    last = clock.parse(row["last_success_at"])
    if not last:
        return "never_run"
    return "stale" if clock.now() - last > timedelta(minutes=2 * interval) else "ok"


def reason_for(row: sqlite3.Row, state: str) -> str | None:
    """Why a source is failing or stale, in plain words."""
    if state == "failing":
        return row["last_error_message"] or "The last refresh failed."
    if state == "stale":
        hours = max(1, int((clock.now() - clock.parse(row["last_success_at"])).total_seconds() // 3600))
        return f"No successful refresh for {hours} hours, so its items may be out of date."
    return None


def listing(conn: sqlite3.Connection) -> list[dict]:
    settings = settings_store.stored(conn)
    muted = set(settings["muted_sources"])
    running = _running(conn)
    since = clock.iso(clock.now() - timedelta(hours=24))
    recent = dict(
        conn.execute(
            "SELECT source_id, count(*) FROM items WHERE fetched_at >= ? GROUP BY source_id", (since,)
        ).fetchall()
    )
    out = []
    for row in conn.execute("SELECT * FROM sources ORDER BY category, name"):
        configured = registry.configured(dict(row))
        interval = pipeline.effective_interval(row, settings)
        # A paid source says in plain words why it will not run.
        refusal = x_billing.blocker(conn) if row["adapter"] == "x" else None
        configured = configured and (not refusal or refusal[0] != "not_configured")
        error = (
            {"code": refusal[0], "message": refusal[1]}
            if refusal
            else {"code": row["last_error_code"], "message": row["last_error_message"] or ""}
            if row["last_error_code"]
            else None
        )
        state = state_of(
            row, configured, row["id"] in running, interval, bool(refusal and refusal[0] == "blocked")
        )
        out.append(
            {
                "id": row["id"],
                "name": row["name"],
                "kind": row["kind"],
                "category": row["category"],
                "platform": row["platform"],
                "url": row["url"],
                "enabled": bool(row["enabled"]),
                "requires_key": bool(row["requires_key"]),
                "configured": configured,
                "muted": bool(row["muted"]) or row["id"] in muted,
                "state": state,
                "reason": refusal[1] if refusal else reason_for(row, state),
                "interval_minutes": interval,
                "last_success_at": row["last_success_at"],
                "last_attempt_at": row["last_attempt_at"],
                "next_attempt_at": row["next_attempt_at"],
                "last_error": error,
                "item_count": row["item_count"],
                "items_last_24h": recent.get(row["id"], 0),
            }
        )
    return out


def counts(conn: sqlite3.Connection) -> dict:
    out = dict.fromkeys(("ok", "stale", "failing", "not_configured", "disabled", "never_run", "blocked"), 0)
    last = None
    for source in listing(conn):
        if source["id"] == "manual":
            continue
        state = "never_run" if source["state"] == "running" else source["state"]
        out[state] += 1
        last = max(filter(None, (last, source["last_success_at"])), default=None)
    active = conn.execute(
        "SELECT 1 FROM jobs WHERE state IN ('queued','running') AND kind IN ('refresh_source','refresh_all')"
    ).fetchone()
    return {**out, "last_success_at": last, "refreshing": active is not None}


def one(conn: sqlite3.Connection, source_id: str) -> dict:
    found = next((s for s in listing(conn) if s["id"] == source_id), None)
    if not found:
        raise not_found("Source")
    return found


def update(conn: sqlite3.Connection, source_id: str, patch: dict) -> dict:
    row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if not row:
        raise not_found("Source")
    if patch.get("enabled") is not None:
        if patch["enabled"] and row["adapter"] == "unavailable":
            raise ApiError(409, "conflict", "Richard cannot read this source, so it stays off.")
        conn.execute(
            "UPDATE sources SET enabled=?, next_attempt_at=NULL WHERE id=?",
            (int(patch["enabled"]), source_id),
        )
    if patch.get("muted") is not None:
        conn.execute("UPDATE sources SET muted=? WHERE id=?", (int(patch["muted"]), source_id))
        muted = settings_store.value(conn, "muted_sources")
        if not patch["muted"] and source_id in muted:
            settings_store.update(conn, {"muted_sources": [m for m in muted if m != source_id]})
    if patch.get("interval_minutes") is not None:
        cfg = json.loads(row["config_json"])
        cfg["owner_interval"] = patch["interval_minutes"]
        conn.execute(
            "UPDATE sources SET config_json=?, next_attempt_at=NULL WHERE id=?", (json.dumps(cfg), source_id)
        )
    return one(conn, source_id)


def _require_real(conn: sqlite3.Connection) -> None:
    if db.workspace_name(conn) == "sample":
        raise ApiError(409, "sample_workspace", "The sample workspace never fetches real sources.")


def refresh_one(conn: sqlite3.Connection, source_id: str) -> str:
    _require_real(conn)
    row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if not row:
        raise not_found("Source")
    if row["adapter"] == "x" and (refusal := x_billing.blocker(conn)):
        raise ApiError(409, "budget" if refusal[0] == "blocked" else "not_configured", refusal[1])
    if row["adapter"] not in registry.FETCHERS or not registry.configured(dict(row)):
        raise ApiError(409, "not_configured", "This source is not configured.")
    if not row["enabled"]:
        raise ApiError(409, "disabled", "Turn the source on before refreshing it.")
    return jobs.enqueue(conn, "refresh_source", {"source_id": source_id}, dedupe_key=f"source:{source_id}")


def refresh_all(conn: sqlite3.Connection) -> str:
    _require_real(conn)
    return jobs.enqueue(conn, "refresh_all", dedupe_key="refresh_all")
