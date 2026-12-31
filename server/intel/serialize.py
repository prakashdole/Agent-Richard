"""Turn stored developments into the DevelopmentSummary shape (CONTRACT §8)."""

import json
import sqlite3
from datetime import timedelta

from server import clock, settings_store, taxonomy
from server.intel import developments, rank

LABELS = {
    "independent_test": "Independently tested",
    "author_report": "Reported by author",
    "demo_only": "Demo only",
    "disputed": "Disputed",
    "unverified": "Unverified",
    "rumour": "Rumour or leak",
}
NO_MARKS = {"saved": False, "seen_at": None, "explored_at": None, "hidden": False}


def chunks(values: list, size: int = 400):
    for start in range(0, len(values), size):
        yield values[start : start + size]


def holders(values) -> str:
    return ",".join("?" * len(values))


def marks_for(conn: sqlite3.Connection, entity_type: str, ids: list[str]) -> dict[str, dict]:
    out = {}
    for part in chunks(ids):
        rows = conn.execute(
            f"SELECT * FROM marks WHERE entity_type=? AND entity_id IN ({holders(part)})",
            (entity_type, *part),
        )
        for row in rows:
            out[row["entity_id"]] = {
                "saved": bool(row["saved"]),
                "seen_at": row["seen_at"],
                "explored_at": row["explored_at"],
                "hidden": bool(row["hidden"]),
            }
    return out


class ConceptRefs:
    """slug -> ConceptRef, with the owner's effective status from Worker C's concept_state."""

    def __init__(self, conn: sqlite3.Connection):
        self.concepts = {c["slug"]: c for c in taxonomy.concepts()}
        self.status: dict[str, str] = {}
        try:
            for row in conn.execute("SELECT slug, name, domain FROM concepts WHERE custom=1"):
                self.concepts[row["slug"]] = dict(row)
            self.status = dict(conn.execute("SELECT slug, status FROM concept_state").fetchall())
        except sqlite3.OperationalError:
            pass

    def __call__(self, slugs: list[str]) -> list[dict]:
        out = []
        for slug in slugs:
            concept = self.concepts.get(slug)
            if concept:
                out.append(
                    {
                        "slug": slug,
                        "name": concept["name"],
                        "domain": concept["domain"],
                        "status": self.status.get(slug, "unexplored"),
                    }
                )
        return out


def previous_visit(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT value FROM app_state WHERE key='previous_visit_at'").fetchone()
    return row[0] if row else None


def today_start(conn: sqlite3.Connection) -> str:
    """Start of Today's window: the last 36 hours, widened to three days on a quiet day."""
    from server.intel.queries import visibility  # queries imports this module

    where, params = visibility(conn, False)
    start = clock.iso(clock.now() - timedelta(hours=36))
    found = conn.execute(
        f"SELECT count(*) FROM developments d WHERE {' AND '.join(where)} AND d.event_at >= ?",
        (*params, start),
    ).fetchone()[0]
    return start if found >= 5 else clock.iso(clock.now() - timedelta(days=3))


# The one definition of "new", behind Today's counts, `new_since_visit=1` and `is_new_since_visit`.
NEW_SQL = "d.first_seen_at > ? AND d.event_at >= ?"


def new_rule(conn: sqlite3.Connection) -> tuple[str, str]:
    """(first seen after, event from), the two parameters of NEW_SQL.

    After a visit: first seen since then, leaving out backlog more than 3 days older than it.
    On a first visit: everything in Today's window, so the first value is "".
    """
    previous = previous_visit(conn)
    moment = clock.parse(previous)
    if moment:
        return previous, clock.iso(moment - timedelta(days=3))
    return "", today_start(conn)


def new_since(rule: tuple[str, str], first_seen_at: str, event_at: str) -> bool:
    """NEW_SQL for one row already in memory."""
    return first_seen_at > rule[0] and event_at >= rule[1]


class Serializer:
    """Lookups shared while serialising many developments in one request."""

    def __init__(self, conn: sqlite3.Connection, profile: dict | None = None):
        self.conn = conn
        self.profile = profile
        self.weights = settings_store.stored(conn)["ranking_weights"]
        self.concepts = ConceptRefs(conn)
        self.companies = dict(conn.execute("SELECT id, name FROM companies").fetchall())
        self.new_rule = new_rule(conn)
        self.now = clock.now()

    def values(self, row: sqlite3.Row, dev: dict) -> tuple[dict, int, int]:
        """Stored factors; personal relevance recomputed when a current profile is given."""
        values = json.loads(row["factors_json"])
        if len(values) != 8:
            values = rank.factors(dev, self.profile or {}, self.now)
        elif self.profile is not None:
            values["personal_relevance"] = rank.personal_relevance(dev, self.profile)
        global_score, personal_score = rank.scores(values, self.weights)
        return values, global_score, personal_score

    def summaries(self, ids: list[str]) -> list[dict]:
        conn = self.conn
        rows: dict[str, sqlite3.Row] = {}
        sources: dict[str, str] = {}
        for part in chunks(ids):
            for row in conn.execute(f"SELECT * FROM developments WHERE id IN ({holders(part)})", part):
                rows[row["id"]] = row
            item_ids = [rows[i]["primary_item_id"] for i in part if i in rows]
            if item_ids:
                query = (
                    "SELECT i.id, coalesce(s.name, i.platform) FROM items i LEFT JOIN sources s "
                    f"ON s.id=i.source_id WHERE i.id IN ({holders(item_ids)})"
                )
                sources.update(dict(conn.execute(query, item_ids).fetchall()))
        model_ids = list({m for row in rows.values() for m in json.loads(row["models_json"])})
        models: dict[str, str] = {}
        for part in chunks(model_ids):
            query = f"SELECT id, name FROM models WHERE id IN ({holders(part)})"
            models.update(dict(conn.execute(query, part).fetchall()))
        marks = marks_for(conn, "development", list(rows))
        out = []
        for dev_id in ids:
            row = rows.get(dev_id)
            if row is None:
                continue
            dev = developments.facts_of(conn, row)
            values, global_score, personal_score = self.values(row, dev)
            personal_level = rank.level(personal_score)
            if values["personal_relevance"]["value"] < 0.2:
                personal_level = "low"
            watch = rank.watch_only(values)
            out.append(
                {
                    "id": dev_id,
                    "kind": row["kind"],
                    "subkinds": dev["subkinds"],
                    "title": row["title"],
                    "summary": row["summary"],
                    "published_at": row["published_at"],
                    "first_seen_at": row["first_seen_at"],
                    "last_updated_at": row["last_updated_at"],
                    "primary_url": row["primary_url"],
                    "primary_source": sources.get(row["primary_item_id"], "Unknown source"),
                    "source_count": dev.get("source_count", 1),
                    "independent_source_count": dev.get("independent_count", 0),
                    "evidence": row["evidence"],
                    "evidence_label": LABELS[row["evidence"]],
                    "global_score": global_score,
                    "personal_score": personal_score,
                    "global_level": rank.level(global_score),
                    "personal_level": personal_level,
                    "top_reasons": rank.top_reasons(values),
                    "concepts": self.concepts(dev["concepts"]),
                    "companies": [{"id": c, "name": self.companies.get(c, c)} for c in dev["companies"]],
                    "models": [
                        {"id": m, "name": models[m]} for m in json.loads(row["models_json"]) if m in models
                    ],
                    "marks": marks.get(dev_id, dict(NO_MARKS)),
                    "is_new_since_visit": new_since(self.new_rule, row["first_seen_at"], row["event_at"]),
                    "is_breaking": rank.is_breaking(global_score, values, dev, self.now),
                    "watch_only": watch,
                    # Dropped by the response model until DevelopmentSummary (C's schemas) declares it.
                    "sentiment": row["sentiment"],
                }
            )
        return out


def development_summaries(
    conn: sqlite3.Connection, ids: list[str], *, profile: dict | None = None
) -> list[dict]:
    """DevelopmentSummary dicts in the order of `ids`; unknown ids are skipped."""
    return Serializer(conn, profile).summaries(ids) if ids else []
