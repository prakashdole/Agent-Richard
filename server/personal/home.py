"""The personal half of `/home` and the progress part of a briefing."""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta

from server import clock
from server.personal import activities, connect, importer, knowledge, store

WINDOW_DAYS = 14
MOVABLE = knowledge.LEVEL


def _levels(reached: Counter) -> str:
    """ ", to explored" or ": 17 to encountered, 3 to explored", lowest level first."""
    levels = [level for level in MOVABLE if reached[level]]
    if not levels:
        return ""
    if len(levels) == 1:
        return f", to {levels[0]}"
    return ": " + ", ".join(f"{reached[level]} to {level}" for level in levels)


def progress(conn: sqlite3.Connection, *, days: int = WINDOW_DAYS) -> dict:
    """Counts with denominators and one factual sentence. No score, no encouragement."""
    knowledge.sync_marks(conn)
    concepts = store.concept_map(conn)
    since = clock.iso(clock.now() - timedelta(days=days))
    earlier: dict[str, list] = {}
    changed: set[str] = set()
    for row in conn.execute("SELECT * FROM evidence"):
        if row["at"] < since:
            earlier.setdefault(row["concept_slug"], []).append(dict(row))
        else:
            changed.add(row["concept_slug"])
    reached: Counter = Counter()  # level now held -> concepts that moved up to it
    for slug in changed:
        if slug not in concepts:
            continue
        before = knowledge.project(earlier.get(slug, []))["status"]
        now = concepts[slug]["status"]
        # "needs attention" is a flag, not a level.
        if now in MOVABLE and before in MOVABLE and MOVABLE[now] > MOVABLE[before]:
            reached[now] += 1
    moved = sum(reached.values())
    start = (date.fromisoformat(store.today(conn)) - timedelta(days=days - 1)).isoformat()
    totals = activities.day_totals(conn, start, store.today(conn))
    count = sum(d["count"] for d in totals.values())
    selected = store.curriculum(conn, concepts)

    def one(sql: str) -> int:
        return conn.execute(sql).fetchone()[0]

    window = "day" if days == 1 else f"{days} days"
    if count:
        observation = (
            f"In the last {window} you recorded {count} activit{'y' if count == 1 else 'ies'} on "
            f"{len(totals)} day{'' if len(totals) == 1 else 's'}, and {moved} concept{'' if moved == 1 else 's'} "
            f"moved up a level{_levels(reached)}."
        )
    else:
        observation = f"No activity recorded in the last {window}."
    return {
        "window_days": days,
        "observation": observation,
        "concepts_moved_up": moved,
        "concepts_needing_attention": sum(1 for c in concepts.values() if c["status"] == "needs_attention"),
        "demonstrated": {
            "count": sum(1 for c in concepts.values() if c["demonstrated"]),
            "of": len(concepts),
        },
        "curriculum": {
            "explored_or_above": sum(
                1 for s in selected if concepts[s]["status"] not in ("unexplored", "encountered")
            ),
            "selected": len(selected),
        },
        "open_problems": one(
            "SELECT count(*) FROM activities WHERE kind='problem' AND COALESCE(state,'open')='open'"
        ),
        "unfinished": one(
            "SELECT count(*) FROM activities WHERE kind='unfinished' AND COALESCE(state,'open')='open'"
        ),
    }


def recent_activity(conn: sqlite3.Connection) -> dict:
    today = date.fromisoformat(store.today(conn))
    items, _ = activities.listing(conn, limit=8)
    return {
        "heatmap": activities.heatmap(
            conn, (today - timedelta(days=WINDOW_DAYS - 1)).isoformat(), today.isoformat()
        ),
        "items": items,
    }


def home_personal(
    conn: sqlite3.Connection, *, now: datetime, day: str, previous_visit_at: str | None
) -> dict:
    importer.purge_expired(conn)
    knowledge.sync_marks(conn)
    relevant = connect.personalised(conn)
    missed = [
        item
        for item in connect.missed(conn, "week")
        if item["your_status"] not in ("already_explored", "already_researched")
    ]
    return {
        "relevant": relevant[:6],
        "recent_activity": recent_activity(conn),
        "progress": progress(conn),
        "missed": missed[:5],
        "project_changes": [item for item in relevant if item["link"] and item["link"]["type"] == "project"][
            :5
        ],
        "freshness": connect.freshness(conn, limit=5),
    }
