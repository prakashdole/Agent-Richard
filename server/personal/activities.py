"""Daily activity: manual log, automatic entries, heatmap and history.

Definitions: an active (productive) day has at least one activity; an inactive day in a
period has none. Days after today are not counted. Heatmap levels 1–4 are quartiles of
the activity count over the active days in the requested range.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, timedelta

from server import clock, search
from server.errors import ApiError
from server.ids import new_id
from server.personal import store

KINDS = (
    "worked",
    "researched",
    "studied",
    "built",
    "experimented",
    "problem",
    "solved",
    "decision",
    "concept",
    "unfinished",
)
STATEFUL = ("problem", "unfinished")


def index(conn: sqlite3.Connection, activity_id: str) -> None:
    row = conn.execute("SELECT * FROM activities WHERE id=?", (activity_id,)).fetchone()
    if row:
        search.upsert(
            conn,
            "activity",
            activity_id,
            row["title"],
            row["details"],
            [row["kind"], *store.loads(row["concepts_json"], [])],
            row["day"],
            search.route_for("activity", activity_id),
        )


def add(
    conn: sqlite3.Connection,
    *,
    kind: str,
    title: str,
    day: str,
    details: str | None = None,
    minutes: int | None = None,
    project_id: str | None = None,
    concepts: list[str] | None = None,
    source: str = "manual",
    source_ref: str | None = None,
    ai_assisted: str = "unknown",
    state: str | None = None,
    auto_key: str | None = None,
) -> str:
    """Insert one activity. With an `auto_key` it is created once and then left alone."""
    if auto_key:
        row = conn.execute("SELECT id FROM activities WHERE auto_key=?", (auto_key,)).fetchone()
        if row:
            return row[0]
    activity_id, stamp = new_id("act"), clock.now_iso()
    conn.execute(
        "INSERT INTO activities(id, day, kind, title, details, minutes, project_id, concepts_json, source, "
        "source_ref, ai_assisted, state, created_at, updated_at, auto_key) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            activity_id,
            day,
            kind,
            title[:200],
            details,
            minutes,
            project_id,
            store.dumps(list(dict.fromkeys(concepts or []))),
            source,
            source_ref,
            ai_assisted,
            state,
            stamp,
            stamp,
            auto_key,
        ),
    )
    index(conn, activity_id)
    touch_project(conn, project_id, day)
    return activity_id


def touch_project(conn: sqlite3.Connection, project_id: str | None, day: str | None = None) -> None:
    """Move a project's last activity forward."""
    if not project_id:
        return
    stamp = clock.now_iso()
    if day and day < store.today(conn):
        stamp = store.day_start(conn, day)
    conn.execute(
        "UPDATE projects SET last_activity_at=max(COALESCE(last_activity_at,''), ?), updated_at=? WHERE id=?",
        (stamp, clock.now_iso(), project_id),
    )


def remove(conn: sqlite3.Connection, where: str, args: tuple) -> int:
    ids = [r[0] for r in conn.execute(f"SELECT id FROM activities WHERE {where}", args)]
    for activity_id in ids:
        search.delete(conn, "activity", activity_id)
        conn.execute("DELETE FROM activities WHERE id=?", (activity_id,))
    return len(ids)


# --- shapes ------------------------------------------------------------------------


def shape(conn: sqlite3.Connection, row: sqlite3.Row, concepts: dict) -> dict:
    ref = None
    if row["source_ref"]:
        kind, _, entity_id = row["source_ref"].partition(":")
        ref = store.lookup_ref(conn, kind, entity_id)
    return {
        "id": row["id"],
        "day": row["day"],
        "kind": row["kind"],
        "title": row["title"],
        "details": row["details"],
        "minutes": row["minutes"],
        "project": store.project_ref(conn, row["project_id"]),
        "concepts": store.concept_refs(conn, store.loads(row["concepts_json"], []), concepts),
        "source": row["source"],
        "source_ref": ref,
        "ai_assisted": row["ai_assisted"] or "unknown",
        "state": row["state"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get(conn: sqlite3.Connection, activity_id: str) -> dict:
    row = conn.execute("SELECT * FROM activities WHERE id=?", (activity_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "No such activity.")
    return shape(conn, row, store.concept_map(conn))


def listing(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    kind: str | None = None,
    topic: str | None = None,
    source: str | None = None,
    project: str | None = None,
    state: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    where, args = ["1"], []
    for column, value in (("kind", kind), ("source", source), ("project_id", project), ("state", state)):
        if value:
            where.append(f"{column}=?")
            args.append(value)
    if q:
        where.append("(title LIKE ? OR COALESCE(details,'') LIKE ?)")
        args += [f"%{q}%", f"%{q}%"]
    if topic:
        where.append("EXISTS (SELECT 1 FROM json_each(activities.concepts_json) j WHERE j.value=?)")
        args.append(topic)
    if start:
        where.append("day >= ?")
        args.append(start[:10])
    if end:
        where.append("day <= ?")
        args.append(end[:10])
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT count(*) FROM activities WHERE {clause}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM activities WHERE {clause} ORDER BY day DESC, created_at DESC, id DESC "
        "LIMIT ? OFFSET ?",
        [*args, limit, offset],
    ).fetchall()
    concepts = store.concept_map(conn)
    return [shape(conn, r, concepts) for r in rows], total


# --- owner changes -------------------------------------------------------------------


def _check(conn: sqlite3.Connection, data: dict) -> None:
    if data.get("day") is not None:
        day = store.parse_day(data["day"])
        if not day or len(data["day"]) != 10:
            raise ApiError(422, "invalid", "Use a date like 2026-12-31.", fields={"day": "Invalid date."})
        if day.isoformat() > store.today(conn):
            raise ApiError(422, "invalid", "Activities cannot be in the future.", fields={"day": "Future."})
    if data.get("project_id") and not store.project_ref(conn, data["project_id"]):
        raise ApiError(422, "invalid", "That project does not exist.", fields={"project_id": "Not found."})
    if data.get("concepts"):
        known = store.concept_map(conn)
        unknown = [s for s in data["concepts"] if s not in known]
        if unknown:
            raise ApiError(
                422, "invalid", "Unknown concept.", fields={"concepts": "Unknown: " + ", ".join(unknown[:5])}
            )


def create(conn: sqlite3.Connection, body: dict) -> dict:
    from server.personal import knowledge

    _check(conn, body)
    concepts = body.get("concepts")
    if concepts is None:  # automatic tags, editable afterwards
        concepts = store.matcher_for(conn).match(f"{body['title']}. {body.get('details') or ''}")
    activity_id = add(
        conn,
        kind=body["kind"],
        title=body["title"].strip(),
        day=body.get("day") or store.today(conn),
        details=body.get("details"),
        minutes=body.get("minutes"),
        project_id=body.get("project_id"),
        concepts=concepts,
        ai_assisted=body.get("ai_assisted") or "unknown",
        state=body.get("state") or ("open" if body["kind"] in STATEFUL else None),
    )
    knowledge.recompute(conn)
    return get(conn, activity_id)


def update(conn: sqlite3.Connection, activity_id: str, patch: dict) -> dict:
    from server.personal import knowledge

    get(conn, activity_id)
    _check(conn, patch)
    columns = {}
    for key, value in patch.items():
        if key == "concepts":
            columns["concepts_json"] = store.dumps(value or [])
        elif key in ("kind", "title", "day", "ai_assisted") and value is None:
            continue  # required columns cannot be cleared
        else:
            columns[key] = value
    if columns:
        sets = ", ".join(f"{name}=?" for name in columns)
        conn.execute(
            f"UPDATE activities SET {sets}, owner_edited=1, updated_at=? WHERE id=?",
            (*columns.values(), clock.now_iso(), activity_id),
        )
        index(conn, activity_id)
        knowledge.recompute(conn)
    return get(conn, activity_id)


def delete(conn: sqlite3.Connection, activity_id: str) -> dict:
    from server.personal import knowledge

    if not remove(conn, "id=?", (activity_id,)):
        raise ApiError(404, "not_found", "No such activity.")
    conn.execute(
        "DELETE FROM evidence WHERE source_type='activity' AND source_id=?",
        (activity_id,),
    )
    knowledge.recompute(conn)
    return {"deleted": True, "affected": {"activities": 1}}


# --- heatmap and history ---------------------------------------------------------------


def _levels(counts: list[int]):
    """A function from a day's count to 0–4, by quartiles over active days."""
    ordered = sorted(c for c in counts if c)
    if not ordered:
        return lambda count: 0
    cuts = [ordered[int((len(ordered) - 1) * q)] for q in (0.25, 0.5, 0.75)]

    def level(count: int) -> int:
        if not count:
            return 0
        return 1 + sum(count > cut for cut in cuts)

    return level


def day_totals(conn: sqlite3.Connection, start: str, end: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in conn.execute(
        "SELECT day, kind, count(*) AS n, COALESCE(sum(minutes),0) AS m FROM activities "
        "WHERE day >= ? AND day <= ? GROUP BY day, kind",
        (start, end),
    ):
        day = out.setdefault(row["day"], {"count": 0, "minutes": 0, "kinds": {}})
        day["count"] += row["n"]
        day["minutes"] += row["m"]
        day["kinds"][row["kind"]] = row["n"]
    return out


def _days(start: date, end: date):
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)


def heatmap(conn: sqlite3.Connection, start: str | None = None, end: str | None = None) -> list[dict]:
    """Every day in the range, including days with nothing. Defaults to the last 53 weeks."""
    last = store.parse_day(end) or date.fromisoformat(store.today(conn))
    first = store.parse_day(start) or last - timedelta(days=370)
    if first > last or (last - first).days > 800:
        raise ApiError(422, "invalid", "Choose a range of up to 800 days, start before end.")
    totals = day_totals(conn, first.isoformat(), last.isoformat())
    level = _levels([d["count"] for d in totals.values()])
    empty = {"count": 0, "minutes": 0, "kinds": {}}
    return [
        {
            "day": day.isoformat(),
            **(entry := totals.get(day.isoformat(), empty)),
            "level": level(entry["count"]),
        }
        for day in _days(first, last)
    ]


def period_bounds(period: str, anchor: date) -> tuple[date, date]:
    """Calendar day, ISO week (Monday first) or calendar month containing `anchor`."""
    if period == "day":
        return anchor, anchor
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    start = anchor.replace(day=1)
    following = (start + timedelta(days=32)).replace(day=1)
    return start, following - timedelta(days=1)


def history(conn: sqlite3.Connection, period: str, anchor: str | None = None) -> dict:
    today = date.fromisoformat(store.today(conn))
    if anchor and not store.parse_day(anchor):
        raise ApiError(422, "invalid", "Use a date like 2026-12-31.", fields={"anchor": "Invalid date."})
    start, end = period_bounds(period, store.parse_day(anchor) or today)
    totals = day_totals(conn, start.isoformat(), end.isoformat())
    by_kind: Counter = Counter()
    buckets = []
    for day in _days(start, end):
        entry = totals.get(day.isoformat(), {"count": 0, "minutes": 0, "kinds": {}})
        by_kind.update(entry["kinds"])
        buckets.append(
            {
                "from": day.isoformat(),
                "to": day.isoformat(),
                "count": entry["count"],
                "minutes": entry["minutes"],
                "by_kind": entry["kinds"],
            }
        )
    elapsed = max(0, (min(end, today) - start).days + 1)
    active = sum(1 for d in _days(start, min(end, today)) if d.isoformat() in totals)
    items, _ = listing(conn, start=start.isoformat(), end=end.isoformat(), limit=500)
    return {
        "period": period,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "totals": {
            "count": sum(b["count"] for b in buckets),
            "minutes": sum(b["minutes"] for b in buckets),
            "by_kind": dict(by_kind),
            "active_days": active,
            "inactive_days": elapsed - active,
            "days": elapsed,
        },
        "buckets": buckets,
        "items": items,
    }
