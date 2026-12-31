"""Read models, papers, capabilities, technologies and repositories in their API shapes."""

import json
import sqlite3
from datetime import timedelta

from server import clock, search
from server.errors import not_found
from server.intel import modelsdb, registry
from server.intel import technologies as tech
from server.intel.serialize import ConceptRefs, holders, marks_for, new_rule, new_since

FACT_KEYS = ("source_url", "source_name", "retrieved_at", "kind")


def fts_ids(q: str | None, entity_type: str) -> tuple[str | None, list]:
    """A SQL condition restricting `id` to full-text matches, or an impossible one."""
    if not q:
        return None, []
    expression = search.match_expression(q)
    if expression is None:
        return "0", []
    return (
        "id IN (SELECT entity_id FROM search_index WHERE search_index MATCH ? AND entity_type=?)",
        [expression, entity_type],
    )


def paged(conn, table: str, where: list[str], params: list, order: str, limit: int, offset: int):
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = conn.execute(f"SELECT count(*) FROM {table} {clause}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM {table} {clause} ORDER BY {order} LIMIT ? OFFSET ?", (*params, limit, offset)
    ).fetchall()
    return rows, total


def _dated(
    conn: sqlite3.Connection, day: str, instant: str, is_day: str, date_from: str | None, date_to: str | None
) -> tuple[list[str], list]:
    """`from` / `to` for rows holding either a calendar day or an instant; `is_day` (SQL) says which."""
    tz = clock.tz(conn)
    where, params = [], []
    for operator, value, bound in zip(
        (">=", "<="), (date_from, date_to), clock.bounds(date_from, date_to, tz), strict=True
    ):
        if bound:
            where.append(f"CASE WHEN {is_day} THEN {day} {operator} ? ELSE {instant} {operator} ? END")
            params += [clock.day_of(value, tz), bound]
    return where, params


def saved_only(entity_type: str) -> str:
    return (
        f"EXISTS (SELECT 1 FROM marks m WHERE m.entity_type='{entity_type}' AND m.entity_id=id AND m.saved=1)"
    )


# --- models ------------------------------------------------------------------------


def known_developers(conn: sqlite3.Connection) -> list[str]:
    """Lower-case names of labs and companies: the companies list, the catalogue and Epoch's data."""
    names = set(registry.OTHER_DEVELOPERS)
    for row in conn.execute("SELECT id, name, hf_org, github_org FROM companies"):
        names.update(value.lower() for value in row if value)
    for row in conn.execute(
        "SELECT DISTINCT developer_id FROM models WHERE developer_id IS NOT NULL AND facts_json LIKE ?",
        (f"%{modelsdb.SOURCE_NAMES['epoch']}%",),
    ):
        names.add(row[0].lower())
    return sorted(names)


def community_condition(conn: sqlite3.Connection, community: bool) -> tuple[str, list[str]]:
    """SQL choosing community uploads, or the models of known developers."""
    names = known_developers(conn)
    test = f"lower(coalesce(developer_id, '')) {'NOT IN' if community else 'IN'} ({holders(names)})"
    return test, names


class Models:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.companies = dict(conn.execute("SELECT id, name FROM companies").fetchall())
        self.new_rule = new_rule(conn)
        self.known = set(known_developers(conn))

    def is_new(self, row: sqlite3.Row) -> bool:
        return new_since(
            self.new_rule,
            row["first_seen_at"],
            (row["release_date"] or row["first_seen_at"])[:10] + "T23:59:59Z",
        )

    def summary(self, row: sqlite3.Row) -> dict:
        pricing = json.loads(row["pricing_json"])
        return {
            "id": row["id"],
            "name": row["name"],
            "developer": self.companies.get(row["developer_id"], row["developer_id"]),
            "release_date": row["release_date"],
            "categories": json.loads(row["categories_json"]),
            "open_weights": None if row["open_weights"] is None else bool(row["open_weights"]),
            "architecture": row["architecture"],
            "context_input_tokens": row["context_input_tokens"],
            "input_per_m": pricing.get("input_per_m"),
            "output_per_m": pricing.get("output_per_m"),
            "development_id": row["development_id"],
            "is_new_since_visit": self.is_new(row),
            "community": (row["developer_id"] or "").lower() not in self.known,
        }

    def fact(self, facts: dict, key: str, value) -> dict:
        source = facts.get(key)
        if value is None or not source:
            return {"value": None, **dict.fromkeys(FACT_KEYS)}
        return {"value": value, **{k: source.get(k) for k in FACT_KEYS}}

    def detail(self, model_id: str) -> dict:
        from server.intel import bench
        from server.intel.serialize import development_summaries

        conn = self.conn
        row = conn.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
        if not row:
            raise not_found("Model")
        facts = json.loads(row["facts_json"])
        groups = {
            g: json.loads(row[f"{g}_json"])
            for g in ("capabilities", "speed", "pricing", "deployment", "availability")
        }

        def grouped(group: str, names: tuple[str, ...]) -> dict:
            return {n: self.fact(facts, f"{group}.{n}", groups[group].get(n)) for n in names}

        def column(name: str):
            value = row[name]
            if name == "open_weights" and value is not None:
                return bool(value)
            return value

        previous = None
        if row["previous_model_id"]:
            found = conn.execute(
                "SELECT id, name FROM models WHERE id=?", (row["previous_model_id"],)
            ).fetchone()
            previous = dict(found) if found else None
        dev_ids = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM developments WHERE status='active' AND instr(models_json, ?) > 0 "
                "ORDER BY event_at DESC LIMIT 20",
                (json.dumps(model_id),),
            )
        ]
        prices = conn.execute(
            "SELECT * FROM prices WHERE model_id=? OR model_name=? ORDER BY observed_at DESC, id DESC LIMIT 100",
            (model_id, row["name"]),
        ).fetchall()
        return {
            **self.summary(row),
            "developer_id": row["developer_id"],
            "version": self.fact(facts, "version", row["version"]),
            "release": self.fact(facts, "release_date", row["release_date"]),
            "architecture_fact": self.fact(facts, "architecture", row["architecture"]),
            "params_total_b": self.fact(facts, "params_total_b", row["params_total_b"]),
            "params_active_b": self.fact(facts, "params_active_b", row["params_active_b"]),
            "context_input": self.fact(facts, "context_input_tokens", row["context_input_tokens"]),
            "context_output": self.fact(facts, "context_output_tokens", row["context_output_tokens"]),
            "capabilities": grouped("capabilities", ("text", "vision", "audio", "tools", "reasoning")),
            "speed": grouped("speed", ("tps", "ttft_ms", "latency_ms")),
            "pricing": grouped("pricing", ("input_per_m", "output_per_m", "cached_input_per_m", "batch")),
            "deployment": grouped("deployment", ("vram_gb", "engines")),
            "availability": grouped("availability", ("api", "weights_url", "license")),
            "improvements": self.fact(facts, "improvements", column("improvements")),
            "limitations": self.fact(facts, "limitations", column("limitations")),
            "previous_model": previous,
            "benchmarks": bench.results(conn, model=model_id),
            "developments": development_summaries(conn, dev_ids),
            "prices": [dict(p) for p in prices],
            "marks": marks_for(conn, "model", [model_id]).get(
                model_id, {"saved": False, "seen_at": None, "explored_at": None, "hidden": False}
            ),
        }


def model_list(
    conn: sqlite3.Connection,
    *,
    q=None,
    company=None,
    category=None,
    open_weights=None,
    community=None,
    date_from=None,
    date_to=None,
    sort="newest",
    saved=False,
    limit=50,
    offset=0,
):
    where, params = [], []
    condition, values = fts_ids(q, "model")
    if condition:
        where.append(condition)
        params += values
    if company:
        where.append("developer_id=?")
        params.append(company)
    if category:
        where.append("instr(categories_json, ?) > 0")
        params.append(json.dumps(category))
    if open_weights is not None:
        where.append("open_weights=?")
        params.append(int(open_weights))
    if community is not None:
        condition, names = community_condition(conn, community)
        where.append(condition)
        params += names
    # A release date is a day; without one, the instant Richard first saw the model counts.
    conditions, values = _dated(
        conn, "release_date", "first_seen_at", "release_date IS NOT NULL", date_from, date_to
    )
    where += conditions
    params += values
    if saved:
        where.append(saved_only("model"))
    order = "name COLLATE NOCASE, id" if sort == "name" else (
        "coalesce(release_date, substr(first_seen_at, 1, 10)) DESC, first_seen_at DESC, id"
    )  # fmt: skip
    rows, total = paged(conn, "models", where, params, order, limit, offset)
    view = Models(conn)
    return [view.summary(r) for r in rows], total


# --- papers ------------------------------------------------------------------------


def paper_shape(row: sqlite3.Row, concepts: ConceptRefs) -> dict:
    trending = json.loads(row["trending_json"])
    return {
        "id": row["id"],
        "arxiv_id": row["arxiv_id"],
        "title": row["title"],
        "authors": json.loads(row["authors_json"]),
        "labs": json.loads(row["labs_json"]),
        "published_at": row["published_at"],
        "url": row["url"],
        "pdf_url": row["pdf_url"],
        "code_url": row["code_url"],
        "weights_url": row["weights_url"],
        "tags": json.loads(row["tags_json"]),
        "trending": {
            "hf_upvotes": trending.get("hf_upvotes"),
            "hn_points": trending.get("hn_points"),
            "discussions": trending.get("discussions", 0),
        },
        "report": json.loads(row["report_json"]),
        "concepts": concepts(json.loads(row["concepts_json"])),
        "development_id": row["development_id"],
    }


PAPER_SCORE = "coalesce((SELECT {} FROM developments d WHERE d.id=papers.development_id), 0)"
PAPER_ORDER = {
    "newest": "published_at DESC, id",
    "importance": PAPER_SCORE.format("global_score") + " DESC, published_at DESC, id",
    "relevance": PAPER_SCORE.format("personal_score") + " DESC, published_at DESC, id",
    "trending": "(coalesce(json_extract(trending_json, '$.hf_upvotes'), 0) * 3 + "
    "coalesce(json_extract(trending_json, '$.hn_points'), 0)) DESC, published_at DESC, id",
}
# Merged or hidden developments take their paper card with them.
PAPER_VISIBLE = (
    "NOT EXISTS (SELECT 1 FROM marks m WHERE m.entity_type='development' AND m.entity_id=papers.development_id "
    "AND m.hidden=1)"
)


def paper_list(
    conn: sqlite3.Connection,
    *,
    q=None,
    topic=None,
    tag=None,
    company=None,
    date_from=None,
    date_to=None,
    sort="newest",
    saved=False,
    include_hidden=False,
    limit=50,
    offset=0,
):
    where, params = [], []
    condition, values = fts_ids(q, "paper")
    if condition:
        where.append(condition)
        params += values
    for column, value in (("concepts_json", topic), ("tags_json", tag)):
        if value:
            where.append(f"instr({column}, ?) > 0")
            params.append(json.dumps(value))
    if company:
        name = conn.execute("SELECT name FROM companies WHERE id=?", (company,)).fetchone()
        where.append("instr(labs_json, ?) > 0")
        params.append(name[0] if name else company)
    for operator, bound in zip((">=", "<="), clock.bounds(date_from, date_to, clock.tz(conn)), strict=True):
        if bound:
            where.append(f"published_at {operator} ?")
            params.append(bound)
    if saved:
        where.append(saved_only("paper"))
    if not include_hidden:
        where.append(PAPER_VISIBLE)
    order = PAPER_ORDER.get(sort, PAPER_ORDER["newest"])
    rows, total = paged(conn, "papers", where, params, order, limit, offset)
    concepts = ConceptRefs(conn)
    return [paper_shape(r, concepts) for r in rows], total


def paper(conn: sqlite3.Connection, paper_id: str) -> dict:
    row = conn.execute("SELECT * FROM papers WHERE id=?", (paper_id,)).fetchone()
    if not row:
        raise not_found("Paper")
    return paper_shape(row, ConceptRefs(conn))


# --- capabilities ------------------------------------------------------------------


def capability_shape(row: sqlite3.Row) -> dict:
    keys = (
        "id", "title", "category", "demo_url", "model", "discovered_by", "discovered_at", "what_happened",
        "conditions", "reproduced", "previous_models", "limitations", "credibility", "credibility_reason",
        "evidence", "development_id",
    )  # fmt: skip
    return {**{k: row[k] for k in keys}, "reproductions": json.loads(row["reproductions_json"])}


def capability_list(
    conn: sqlite3.Connection, *, q=None, category=None, evidence=None, date_from=None, date_to=None,
    saved=False, limit=50, offset=0,
):  # fmt: skip
    where, params = [], []
    condition, values = fts_ids(q, "capability")
    if condition:
        where.append(condition)
        params += values
    for column, value in (("category", category), ("evidence", evidence)):
        if value:
            where.append(f"{column}=?")
            params.append(value)
    # The owner may record just a day; sources give an instant.
    when = "coalesce(discovered_at, created_at)"
    conditions, values = _dated(conn, when, when, f"length({when})=10", date_from, date_to)
    where += conditions
    params += values
    if saved:
        where.append(saved_only("capability"))
    order = "coalesce(discovered_at, created_at) DESC, id"
    rows, total = paged(conn, "capabilities", where, params, order, limit, offset)
    return [capability_shape(r) for r in rows], total


def capability(conn: sqlite3.Connection, capability_id: str) -> dict:
    row = conn.execute("SELECT * FROM capabilities WHERE id=?", (capability_id,)).fetchone()
    if not row:
        raise not_found("Capability")
    return capability_shape(row)


# --- repositories ------------------------------------------------------------------


class Repos:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        today = clock.now().astimezone(clock.tz(conn)).date()
        self.week_ago = (today - timedelta(days=7)).isoformat()
        self.projects: dict[str, list[dict]] = {}
        try:
            for row in conn.execute("SELECT id, name, repos_json FROM projects"):
                for repo in json.loads(row["repos_json"]):
                    key = repo.lower().removeprefix("https://github.com/").strip("/")
                    self.projects.setdefault(key, []).append({"id": row["id"], "name": row["name"]})
        except sqlite3.OperationalError:
            pass

    def delta(self, repo_id: str, stars: int | None) -> int | None:
        """Stars gained over 7 days; unknown until a snapshot that old exists."""
        row = self.conn.execute(
            "SELECT stars FROM repo_snapshots WHERE repo_id=? AND day <= ? ORDER BY day DESC LIMIT 1",
            (repo_id, self.week_ago),
        ).fetchone()
        return stars - row[0] if row and stars is not None else None

    def shape(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "url": row["url"],
            "description": row["description"],
            "stars": row["stars"],
            "stars_delta_7d": self.delta(row["id"], row["stars"]),
            "forks": row["forks"],
            "language": row["language"],
            "topics": json.loads(row["topics_json"]),
            "created_at": row["created_at"],
            "pushed_at": row["pushed_at"],
            "category": row["category"],
            "maintenance": row["maintenance"],
            "latest_release": json.loads(row["latest_release_json"]) if row["latest_release_json"] else None,
            "related_projects": self.projects.get(row["id"].lower(), []),
        }


def repo_list(
    conn: sqlite3.Connection, *, q=None, category=None, maintenance=None, sort="stars", saved=False,
    limit=50, offset=0,
):  # fmt: skip
    where, params = [], []
    condition, values = fts_ids(q, "repo")
    if condition:
        where.append(condition)
        params += values
    for column, value in (("category", category), ("maintenance", maintenance)):
        if value:
            where.append(f"{column}=?")
            params.append(value)
    if saved:
        where.append(saved_only("repo"))
    view = Repos(conn)
    if sort == "growth":
        order = (
            "(stars - (SELECT s.stars FROM repo_snapshots s WHERE s.repo_id=repos.id AND s.day <= "
            f"'{view.week_ago}' ORDER BY s.day DESC LIMIT 1)) DESC NULLS LAST, stars DESC NULLS LAST, id"
        )
    elif sort == "new":
        order = "created_at DESC NULLS LAST, id"
    else:
        order = "stars DESC NULLS LAST, id"
    rows, total = paged(conn, "repos", where, params, order, limit, offset)
    return [view.shape(r) for r in rows], total


def repo(conn: sqlite3.Connection, repo_id: str) -> dict:
    row = conn.execute("SELECT * FROM repos WHERE id=? COLLATE NOCASE", (repo_id,)).fetchone()
    if not row:
        raise not_found("Repository")
    return Repos(conn).shape(row)


def release_shape(row: sqlite3.Row) -> dict:
    keys = ("id", "repo_id", "tag", "name", "published_at", "url")
    return {**{k: row[k] for k in keys}, "highlights": json.loads(row["highlights_json"])}


def releases(conn: sqlite3.Connection, repos: list[str], *, repo=None, q=None, limit=50, offset=0):
    where, params = [f"repo_id IN ({holders(repos)})"], list(repos)
    if repo:
        where, params = ["repo_id=? COLLATE NOCASE"], [repo]
    if q:
        where.append("(highlights_json LIKE ? OR tag LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    rows, total = paged(conn, "releases", where, params, "published_at DESC NULLS LAST, id", limit, offset)
    return [release_shape(r) for r in rows], total


# --- technologies ------------------------------------------------------------------


class Technologies:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.concepts = ConceptRefs(conn)
        self.weeks = tech.recent_weeks(clock.now().date())
        self.repos = Repos(conn)
        self.tagged: dict[str, list[sqlite3.Row]] = {}
        for row in conn.execute(
            "SELECT id, kind, entities_json, primary_url FROM developments "
            "WHERE status='active' AND kind IN ('paper','repo','inference') ORDER BY event_at DESC"
        ):
            for technology in json.loads(row["entities_json"]).get("technologies") or []:
                self.tagged.setdefault(technology, []).append(row)

    def shape(self, row: sqlite3.Row, examples: int = 3) -> dict:
        signals = {
            r["week"]: r
            for r in self.conn.execute("SELECT * FROM technology_signals WHERE technology_id=?", (row["id"],))
        }
        series = [
            {k: (signals[w][k] if w in signals else 0) for k in ("papers", "discussions", "repos")}
            | {"week": w}
            for w in self.weeks
        ]
        papers, repos = [], []
        for dev in self.tagged.get(row["id"], []):
            if dev["kind"] == "paper" and len(papers) < examples:
                found = self.conn.execute(
                    "SELECT * FROM papers WHERE development_id=?", (dev["id"],)
                ).fetchone()
                if found:
                    papers.append(paper_shape(found, self.concepts))
            elif dev["primary_url"].startswith("https://github.com/") and len(repos) < examples:
                name = "/".join(dev["primary_url"].split("/")[3:5])
                found = self.conn.execute("SELECT * FROM repos WHERE id=? COLLATE NOCASE", (name,)).fetchone()
                if found and all(r["id"] != found["id"] for r in repos):
                    repos.append(self.repos.shape(found))
        concept = self.concepts([row["concept_slug"]]) if row["concept_slug"] else []
        return {
            "id": row["id"],
            "name": row["name"],
            "concept": concept[0] if concept else None,
            "first_seen_at": row["first_seen_at"],
            "orgs": json.loads(row["orgs_json"]),
            "trend": row["trend"],
            "evidence_vs_hype": row["evidence_vs_hype"],
            "evidence_reason": row["evidence_reason"],
            "adoption": row["adoption"],
            "series": series if row["first_seen_at"] else [],
            "papers": papers,
            "repos": repos,
        }


def technology_list(conn: sqlite3.Connection, *, q=None, limit=50, offset=0):
    where, params = [], []
    if q:
        where.append("(name LIKE ? OR aliases_json LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    order = (
        "(SELECT coalesce(sum(papers + discussions + repos), 0) FROM technology_signals s "
        "WHERE s.technology_id=technologies.id) DESC, name"
    )
    rows, total = paged(conn, "technologies", where, params, order, limit, offset)
    view = Technologies(conn)
    return [view.shape(r) for r in rows], total


def technology(conn: sqlite3.Connection, technology_id: str) -> dict:
    row = conn.execute("SELECT * FROM technologies WHERE id=?", (technology_id,)).fetchone()
    if not row:
        raise not_found("Technology")
    return Technologies(conn).shape(row, examples=20)
