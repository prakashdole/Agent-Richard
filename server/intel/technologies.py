"""Emerging technology radar (SPEC §2.4): weekly signals, trend and evidence versus hype."""

import json
import sqlite3
from datetime import date, timedelta

from server import clock, search
from server.intel.textutil import word_pattern

WEEKS = 12
TREND_WINDOW = 4
MIN_SIGNALS = 6


def week_of(moment) -> str:
    year, week, _ = moment.isocalendar()
    return f"{year}-W{week:02d}"


def recent_weeks(today: date, count: int = WEEKS) -> list[str]:
    return [week_of(today - timedelta(weeks=i)) for i in range(count - 1, -1, -1)]


class Matcher:
    def __init__(self, conn: sqlite3.Connection):
        self.rows = [
            (row["id"], row["concept_slug"], word_pattern(json.loads(row["aliases_json"])))
            for row in conn.execute("SELECT id, concept_slug, aliases_json FROM technologies")
        ]

    def match(self, text: str, concepts: list[str]) -> list[str]:
        return [tid for tid, concept, pattern in self.rows if concept in concepts or pattern.search(text)]


def trend(counts: list[int]) -> str:
    """Compare the last 4 weeks with the 4 before. Needs 6 signals and data older than 4 weeks."""
    recent, before = sum(counts[-TREND_WINDOW:]), sum(counts[-2 * TREND_WINDOW : -TREND_WINDOW])
    if recent + before < MIN_SIGNALS or not sum(counts[:-TREND_WINDOW]):
        return "insufficient_data"
    if before == 0 or recent > before * 1.5:
        return "rising"
    if recent < before * 0.67:
        return "declining"
    return "steady"


def evidence_vs_hype(papers: int, tests: int, discussions: int) -> tuple[str, str]:
    research = papers + tests
    summary = f"{papers} paper(s), {tests} independent test(s) and {discussions} discussion(s) recorded."
    if research + discussions < 3:
        return "unknown", "Too few items to judge. " + summary
    if research >= 3 and discussions <= research * 4:
        return "supported", "Published work keeps pace with the discussion: " + summary
    if research == 0 and discussions >= 5:
        return "unsupported", "Discussed without any paper or independent test: " + summary
    return "mixed", "Discussion outruns the published evidence so far: " + summary


def refresh(conn: sqlite3.Connection) -> None:
    """Recompute every technology from the developments tagged with it."""
    today = clock.now().date()
    weeks = recent_weeks(today)
    stats: dict[str, dict] = {}
    for row in conn.execute(
        "SELECT kind, event_at, evidence, companies_json, entities_json FROM developments WHERE status='active'"
    ):
        entities = json.loads(row["entities_json"])
        tagged = entities.get("technologies") or []
        if not tagged:
            continue
        moment = clock.parse(row["event_at"])
        week = week_of(moment.date()) if moment else None
        for tid in tagged:
            s = stats.setdefault(
                tid,
                {
                    "weeks": {},
                    "first": row["event_at"],
                    "orgs": set(),
                    "p": 0,
                    "t": 0,
                    "d": 0,
                    "products": [],
                },
            )
            bucket = s["weeks"].setdefault(week, [0, 0, 0])
            discussions = entities.get("discussions", 0)
            is_paper, is_repo = row["kind"] == "paper", row["kind"] == "repo"
            bucket[0] += int(is_paper)
            bucket[1] += discussions
            bucket[2] += int(is_repo)
            s["p"] += int(is_paper)
            s["d"] += discussions
            s["t"] += int(row["evidence"] == "independent_test")
            s["first"] = min(s["first"], row["event_at"])
            s["orgs"].update(json.loads(row["companies_json"]))
            if row["kind"] == "product":
                s["products"].append(row["event_at"])
    names = dict(conn.execute("SELECT id, name FROM companies").fetchall())
    for row in conn.execute("SELECT * FROM technologies").fetchall():
        s = stats.get(row["id"])
        conn.execute("DELETE FROM technology_signals WHERE technology_id=?", (row["id"],))
        if not s:
            values = (None, "[]", "insufficient_data", "unknown", "Nothing recorded yet.", None)
        else:
            series = [s["weeks"].get(w, [0, 0, 0]) for w in weeks]
            for week, (papers, discussions, repos) in zip(weeks, series, strict=True):
                if papers or discussions or repos:
                    conn.execute(
                        "INSERT INTO technology_signals(technology_id, week, papers, discussions, repos) "
                        "VALUES (?,?,?,?,?)",
                        (row["id"], week, papers, discussions, repos),
                    )
            verdict, reason = evidence_vs_hype(s["p"], s["t"], s["d"])
            adoption = f"{len(s['products'])} product announcement(s) recorded" if s["products"] else None
            values = (
                s["first"],
                json.dumps(sorted(names.get(o, o) for o in s["orgs"])),
                trend([sum(v) for v in series]),
                verdict,
                reason,
                adoption,
            )
        conn.execute(
            "UPDATE technologies SET first_seen_at=?, orgs_json=?, trend=?, evidence_vs_hype=?, "
            "evidence_reason=?, adoption=?, updated_at=? WHERE id=?",
            (*values, clock.now_iso(), row["id"]),
        )
        search.upsert(
            conn,
            "technology",
            row["id"],
            row["name"],
            values[4],
            json.loads(row["aliases_json"]),
            clock.day_of(values[0], clock.tz(conn)),
            search.route_for("technology", row["id"]),
        )
