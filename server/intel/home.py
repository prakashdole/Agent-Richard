"""Compose Today (SPEC §5) and the daily, weekly and monthly briefings."""

import logging
import sqlite3
from datetime import timedelta

from server import clock, db, settings_store
from server.intel import alerts, companies, developments, pricing, queries, rank, sources, views
from server.intel.context import build_profile
from server.intel.serialize import (
    NEW_SQL,
    Serializer,
    chunks,
    holders,
    new_rule,
    previous_visit,
    today_start,
)

logger = logging.getLogger(__name__)
TOP, CANDIDATES = 8, 400
EMPTY_PROGRESS = {
    "window_days": 14,
    "observation": "Personal progress is unavailable right now.",
    "concepts_moved_up": 0,
    "concepts_needing_attention": 0,
    "demonstrated": {"count": 0, "of": 0},
    "curriculum": {"explored_or_above": 0, "selected": 0},
    "open_problems": 0,
    "unfinished": 0,
}


class Window:
    """Visible developments since an instant, ranked with the owner's current profile."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.settings = settings_store.stored(conn)
        self.profile = build_profile(conn, self.settings)
        self.serializer = Serializer(conn, self.profile)
        self.cache: dict[str, tuple[int, int, bool]] = {}

    def rows(self, since: str, extra: str = "", params: tuple = ()) -> list[sqlite3.Row]:
        where, values = queries.visibility(self.conn, False)
        where.append("d.event_at >= ?")
        values.append(since)
        if extra:
            where.append(extra)
            values += list(params)
        return self.conn.execute(
            f"SELECT d.* FROM developments d WHERE {' AND '.join(where)} "
            "ORDER BY d.global_score + d.personal_score DESC, d.event_at DESC",
            values,
        ).fetchall()

    def scored(self, row: sqlite3.Row) -> tuple[float, bool]:
        """(combined score, watch only) using live personal relevance."""
        if row["id"] not in self.cache:
            dev = developments.facts_of(self.conn, row)
            values, global_score, personal_score = self.serializer.values(row, dev)
            self.cache[row["id"]] = (global_score, personal_score, rank.watch_only(values))
        global_score, personal_score, watch = self.cache[row["id"]]
        weights = self.settings["briefing_weights"]
        total = weights["global"] + weights["personal"] or 1
        return (weights["global"] * global_score + weights["personal"] * personal_score) / total, watch

    def top(
        self, rows: list[sqlite3.Row], limit: int, *, watch: bool = False, per_source: int = 3
    ) -> list[dict]:
        ranked = []
        for row in rows[:CANDIDATES]:
            score, watch_only = self.scored(row)
            if watch_only == watch:
                ranked.append((score, row["event_at"], row["id"]))
        ranked.sort(reverse=True)
        # One busy source must not fill the list: take at most `per_source` from each first.
        sources = self.primary_sources([dev_id for _, _, dev_id in ranked])
        chosen, overflow, used = [], [], {}
        for _, _, dev_id in ranked:
            source = sources.get(dev_id)
            if used.get(source, 0) < per_source:
                used[source] = used.get(source, 0) + 1
                chosen.append(dev_id)
            else:
                overflow.append(dev_id)
        return self.serializer.summaries((chosen + overflow)[:limit])

    def primary_sources(self, ids: list[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for part in chunks(ids):
            out.update(
                self.conn.execute(
                    "SELECT d.id, i.source_id FROM developments d JOIN items i ON i.id=d.primary_item_id "
                    f"WHERE d.id IN ({holders(part)})",
                    part,
                ).fetchall()
            )
        return out


def _by_kind(rows: list[sqlite3.Row]) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        out[row["kind"]] = out.get(row["kind"], 0) + 1
    return out


def since_block(window: Window) -> dict:
    """What is new since the last visit; on a first visit, what Today's window holds (`new_rule`)."""
    previous = previous_visit(window.conn)
    seen_after, event_from = new_rule(window.conn)
    rows = window.rows(event_from, NEW_SQL, (seen_after, event_from))
    return {
        "previous_visit_at": previous,
        "window_from": seen_after or event_from,
        "first_visit": not seen_after,
        "count": len(rows),
        "by_kind": _by_kind(rows),
        "top": window.top(rows, 6),
    }


def today_block(window: Window) -> dict:
    rows = window.rows(today_start(window.conn))
    return {"top": window.top(rows, TOP, per_source=2), "watch": window.top(rows, 5, watch=True)}


def _new_models(conn: sqlite3.Connection, days: int, limit: int, community_limit: int = 2) -> list[dict]:
    """Recent models: known labs and companies first, then at most two community uploads."""
    since = clock.local_day(clock.now() - timedelta(days=days), clock.tz(conn))
    labs, _ = views.model_list(conn, date_from=since, community=False, limit=limit)
    others, _ = views.model_list(conn, date_from=since, community=True, limit=community_limit)
    return [*labs[: limit - len(others)], *others]


def _trending(conn: sqlite3.Connection) -> dict:
    since = clock.local_day(clock.now() - timedelta(days=14), clock.tz(conn))
    papers, _ = views.paper_list(conn, date_from=since, sort="trending", limit=6)
    technology, _ = views.technology_list(conn, limit=6)
    return {"papers": papers, "technologies": [t for t in technology if t["first_seen_at"]]}


def _watchlist(conn: sqlite3.Connection) -> dict:
    lists = companies.watchlists(conn)
    wanted = list(dict.fromkeys(c for w in lists for c in w["companies"]))
    names = dict(conn.execute("SELECT id, name FROM companies").fetchall())
    since = clock.iso(clock.now() - timedelta(days=14))
    entries = companies.timeline(conn, wanted, limit=15, since=since)
    return {
        "watchlists": lists,
        "entries": [{**entry, "company": names.get(company, company)} for company, entry in entries],
    }


def _personal(conn: sqlite3.Connection, day: str, previous: str | None) -> dict:
    """Worker C's half. A failure there leaves the intelligence half usable."""
    try:
        from server.personal.home import home_personal

        return home_personal(conn, now=clock.now(), day=day, previous_visit_at=previous)
    except Exception as error:  # noqa: BLE001 — category only: the data is private
        logger.error("Personal home failed: %s", type(error).__name__)
        return {
            "relevant": [],
            "recent_activity": {"heatmap": [], "items": []},
            "progress": EMPTY_PROGRESS,
            "missed": [],
            "project_changes": [],
            "freshness": [],
        }


def home(conn: sqlite3.Connection) -> dict:
    now = clock.now()
    window = Window(conn)
    timezone = window.settings["timezone"]
    day = clock.local_day(now, timezone)
    capabilities, _ = views.capability_list(
        conn, date_from=clock.local_day(now - timedelta(days=14), clock.tz(conn)), limit=6
    )
    unseen = conn.execute(
        "SELECT * FROM alerts WHERE seen_at IS NULL ORDER BY created_at DESC, id DESC LIMIT 20"
    ).fetchall()
    return {
        "now": clock.iso(now),
        "day": day,
        "timezone": timezone,
        "workspace": db.workspace_name(conn),
        "since": since_block(window),
        "today": today_block(window),
        "new_models": _new_models(conn, 14, 8),
        "capabilities": capabilities,
        "trending": _trending(conn),
        **_personal(conn, day, previous_visit(conn)),
        "watchlist": _watchlist(conn),
        "alerts": [alerts.shape(row) for row in unseen],
        "sources": sources.counts(conn),
    }


PERIOD_DAYS = {"day": 1, "week": 7, "month": 30}


def briefing(conn: sqlite3.Connection, period: str) -> dict:
    now = clock.now()
    start = now - timedelta(days=PERIOD_DAYS[period])
    window = Window(conn)
    rows = window.rows(clock.iso(start))
    first_day = clock.local_day(start, clock.tz(conn))
    models, _ = views.model_list(conn, date_from=first_day, limit=20)
    papers, _ = views.paper_list(conn, date_from=first_day, sort="trending", limit=10)
    changes = pricing.changes(conn, start=clock.iso(start))
    day = clock.local_day(now, window.settings["timezone"])
    history = {
        "period": period,
        "from": day,
        "to": day,
        "totals": {"count": 0, "minutes": 0, "by_kind": {}, "active_days": 0, "inactive_days": 0, "days": 0},
        "buckets": [],
        "items": [],
    }
    progress, missed = EMPTY_PROGRESS, []
    try:
        from server.personal import activities, connect
        from server.personal import home as personal_home

        history = activities.history(conn, period)
        progress = personal_home.progress(conn, days=PERIOD_DAYS[period])
        missed = connect.missed(conn, "month" if period == "month" else "week")
    except Exception as error:  # noqa: BLE001
        logger.error("Personal briefing failed: %s", type(error).__name__)
    return {
        "period": period,
        "from": clock.iso(start),
        "to": clock.iso(now),
        "intel": {
            "top": window.top(rows, 15),
            "by_kind": _by_kind(rows),
            "models": models,
            "price_changes": changes[:30],
            "papers": papers,
        },
        "personal": {"history": history, "progress": progress},
        "missed": missed,
    }
