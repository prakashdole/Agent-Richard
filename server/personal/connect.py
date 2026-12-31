"""Where the owner's record meets what is happening in AI (SPEC §3.1–3.3).

Every rule is deterministic, names what matched, and links the owner's own record. It
reads B's intelligence tables with plain SQL and never writes to them.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from datetime import timedelta

from server import clock, settings_store
from server.personal import analysis, store

# Too broad to say that one development concerns one of your records.
GENERIC = frozenset(
    [
        "large-language-models",
        "inference",
        "deployment",
        "apis",
        "databases",
        "gpu-architecture",
        "transformers",
        "attention",
        "neural-networks",
        "ai-agents",
        "benchmarks",
        "open-weight-models",
        "pretraining",
        "fine-tuning",
        "datasets",
        "web-development",
        "throughput-latency",
        "batching",
        "multimodal-models",
        "startup-strategy",
        "ai-economics",
        "ai-pricing",
    ]
)
EXPLORED = frozenset(("explored", "understood", "applied", "implemented", "verified", "needs_attention"))
RESEARCH_KINDS = ("researched", "studied", "asked", "discussed", "read")
LABELS = {
    "already_explored": "Already explored",
    "already_researched": "Already researched",
    "partially_explored": "Partially explored",
    "aware_not_investigated": "Aware, haven't investigated",
    "unexplored": "Unexplored",
    "missed": "Missed",
}
_FASTER = re.compile(
    r"\b(?:\d+(?:\.\d+)?\s?(?:x|×|times)\s+faster|faster|speed-?ups?|\d+(?:\.\d+)?%\s+(?:faster|higher "
    r"throughput|lower latency|less memory)|higher throughput|lower latency)\b",
    re.IGNORECASE,
)
_NOT_FASTER = re.compile(
    r"(?:\b(?:no|not|never|fails? to|without)\b|n't)[^.]{0,40}?\b(?:faster|speed|throughput|latency|improv)",
    re.IGNORECASE,
)
_FIXED = re.compile(r"\b(?:fix(?:es|ed)?|resolve[sd]?|no longer|now supports?)\b", re.IGNORECASE)
PRIORITY = (
    "affects_project",
    "cheaper_api",
    "replacement_model",
    "related_problem",
    "answers_question",
    "better_infrastructure",
    "relevant_to_experiment",
    "affects_startup",
    "outside_interests",
)


def _mentions(text: str, term: str) -> bool:
    term = term.strip()
    if len(term) < 3:
        return False
    return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.IGNORECASE))


def _day(stamp: str | None) -> str:
    moment = clock.parse(stamp)
    return f"{moment.day} {moment.strftime('%b %Y')}" if moment else "an earlier date"


def developments(conn: sqlite3.Connection, since: str, limit: int = 400) -> list[dict]:
    """Active, not hidden developments since an instant, most important first."""
    rows = conn.execute(
        "SELECT d.*, m.seen_at, m.explored_at, m.saved FROM developments d "
        "LEFT JOIN marks m ON m.entity_type='development' AND m.entity_id=d.id "
        "WHERE d.status='active' AND d.event_at >= ? AND COALESCE(m.hidden,0)=0 "
        "ORDER BY d.personal_score + d.global_score DESC, d.event_at DESC LIMIT ?",
        (since, limit),
    ).fetchall()
    return [_development(r) for r in rows]


def _development(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["concepts"] = store.loads(item.get("concepts_json"), [])
    item["models"] = [
        m if isinstance(m, str) else str(m.get("id") or m.get("name") or "")
        for m in store.loads(item.get("models_json"), [])
    ]
    item["companies"] = [
        c if isinstance(c, str) else str(c.get("id") or c.get("name") or "")
        for c in store.loads(item.get("companies_json"), [])
    ]
    item["text"] = f"{item['title']}\n{item.get('summary') or ''}"
    return item


class Record:
    """Everything about the owner that the rules compare a development against."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.concepts = store.concept_map(conn)
        matcher = store.matcher_for(conn)
        settings = settings_store.stored(conn)
        self.projects = []
        for row in conn.execute("SELECT * FROM projects WHERE status IN ('active','idea')"):
            technologies = store.loads(row["technologies_json"], [])
            self.projects.append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "technologies": technologies,
                    "repos": store.loads(row["repos_json"], []),
                    "concepts": {s for t in technologies for s in matcher.match(t)} - GENERIC,
                }
            )
        self.experiments = [
            {**dict(r), "spec": store.loads(r["spec_decoding_json"], None) or {}}
            for r in conn.execute("SELECT * FROM experiments ORDER BY COALESCE(run_at, created_at) DESC")
        ]
        self.used_models = list(
            dict.fromkeys(
                [
                    *settings["used_models"],
                    *[e["model_name"] for e in self.experiments if e["model_name"]],
                ]
            )
        )
        self.used_providers = list(settings["used_providers"])
        self.startup = settings["startup"]
        self.problems = self._problems(matcher)
        self.questions = [
            dict(r)
            for r in conn.execute(
                "SELECT f.id, f.text, f.concept_slug, f.conversation_id, c.title, "
                "COALESCE(c.started_at, c.imported_at) AS at FROM findings f "
                "JOIN conversations c ON c.id=f.conversation_id WHERE f.kind='unanswered_question' "
                f"AND f.status != 'rejected' AND c.id NOT IN {store.SUPERSEDED} ORDER BY at DESC LIMIT 100"
            )
        ]

    def _problems(self, matcher) -> list[dict]:
        out = []
        for row in self.conn.execute(
            "SELECT id, title, details, concepts_json, project_id, day FROM activities "
            "WHERE kind='problem' AND COALESCE(state,'open')='open' ORDER BY day DESC LIMIT 100"
        ):
            slugs = set(store.loads(row["concepts_json"], [])) | set(
                matcher.match(f"{row['title']} {row['details'] or ''}")
            )
            out.append(
                {
                    "id": row["id"],
                    "title": row["title"],
                    "concepts": slugs - GENERIC,
                    "at": f"{row['day']}T00:00:00Z",
                }
            )
        for row in self.conn.execute(
            "SELECT id, title, failure_reason, run_at, engine FROM experiments WHERE status='failed'"
        ):
            out.append(
                {
                    "id": row["id"],
                    "title": row["failure_reason"] or row["title"],
                    "concepts": set(matcher.match(f"{row['title']} {row['failure_reason'] or ''}")) - GENERIC,
                    "at": row["run_at"],
                    "type": "experiment",
                    "engine": row["engine"],
                }
            )
        return out

    def names(self, slugs) -> str:
        return ", ".join(self.concepts[s]["name"] for s in sorted(slugs) if s in self.concepts)

    def project_for(self, development: dict) -> tuple[dict, str] | None:
        url = (development.get("primary_url") or "").lower().rstrip("/")
        for project in self.projects:
            repo = next((r for r in project["repos"] if f"github.com/{r.lower()}" in url), None)
            if repo:
                return project, f"It is about {repo}, a repository of {project['name']}."
            used = next((t for t in project["technologies"] if _mentions(development["text"], t)), None)
            if used:
                return project, f"Mentions {used}, which {project['name']} uses."
        for project in self.projects:
            shared = project["concepts"] & set(development["concepts"])
            if shared and development["kind"] in (
                "inference",
                "repo",
                "hardware",
                "product",
                "model_release",
            ):
                return project, f"Concerns {self.names(shared)}, used by {project['name']}."
        return None

    def project_link(self, project: dict) -> dict:
        return store.entity_ref("project", project["id"], project["name"])


# --- what you missed -------------------------------------------------------------------


def _own_record(conn: sqlite3.Connection, development: dict) -> str | None:
    """Why this development counts as already explored by the owner, or None."""
    if development["explored_at"]:
        return f"You marked it explored on {_day(development['explored_at'])}."
    note = conn.execute(
        "SELECT created_at FROM notes WHERE entity_type='development' AND entity_id=? ORDER BY created_at DESC",
        (development["id"],),
    ).fetchone()
    if note:
        return f"You wrote a note on it on {_day(note[0])}."
    read = conn.execute(
        "SELECT read_at FROM resources WHERE development_id=? AND read_status='read'", (development["id"],)
    ).fetchone()
    return f"You read it in your library on {_day(read[0])}." if read else None


def classify(record: Record, development: dict) -> tuple[str, str]:
    """(MissedStatus, one-line reason) for one development."""
    conn = record.conn
    reason = _own_record(conn, development)
    if reason:
        return "already_explored", reason
    specific = [s for s in development["concepts"] if s in record.concepts and s not in GENERIC]
    if specific:
        marks = ",".join("?" * len(specific))
        kinds = ",".join("?" * len(RESEARCH_KINDS))
        rows = conn.execute(
            f"SELECT concept_slug, max(at) FROM evidence WHERE concept_slug IN ({marks}) AND at >= ? "
            f"AND (kind IN ({kinds}) OR strength='demonstrated') AND source_type != 'development' "
            "GROUP BY concept_slug ORDER BY max(at) DESC",
            (*specific, development["event_at"], *RESEARCH_KINDS),
        ).fetchall()
        if rows and len(rows) * 2 >= len(specific):  # most of its subject, not one passing tag
            names = record.names(r[0] for r in rows[:3])
            return (
                "already_researched",
                f"You looked into {names} on {_day(rows[0][1])}, after this appeared.",
            )
    if development["seen_at"] or development["saved"]:
        verb = f"marked it seen on {_day(development['seen_at'])}" if development["seen_at"] else "saved it"
        return "aware_not_investigated", f"You {verb} but have no notes or activity on it."
    model = next((m for m in record.used_models if _mentions(development["text"], m)), None)
    provider = next((p for p in record.used_providers if _mentions(development["text"], p)), None)
    if development["kind"] == "pricing" and (model or provider):
        subject = f"a model you use ({model})" if model else f"a provider you use ({provider})"
        return "missed", f"Pricing change for {subject}, not opened."
    project = record.project_for(development)
    if project:
        return "missed", f"{project[1]} Not opened."
    engaged = [s for s in specific if record.concepts[s]["status"] in EXPLORED]
    if engaged:
        return (
            "partially_explored",
            f"You have explored {record.names(engaged)}, but not opened this development.",
        )
    if model:
        return "missed", f"Concerns a model you use ({model}), not opened."
    if development["personal_score"] >= 60:
        return "missed", "Ranked as highly relevant to you and not opened."
    return "unexplored", "No record of you encountering this or its subject."


ORDER = (
    "missed",
    "aware_not_investigated",
    "partially_explored",
    "unexplored",
    "already_researched",
    "already_explored",
)


def missed(conn: sqlite3.Connection, period: str = "week", limit: int = 30) -> list[dict]:
    from server.intel import serialize

    since = clock.iso(clock.now() - timedelta(days=30 if period == "month" else 7))
    items = developments(conn, since, limit=limit)
    if not items:
        return []
    record = Record(conn)
    judged = {d["id"]: classify(record, d) for d in items}
    ids = sorted(judged, key=lambda i: ORDER.index(judged[i][0]))  # stable: importance order within a status
    return [
        {
            "development": summary,
            "your_status": judged[summary["id"]][0],
            "status_label": LABELS[judged[summary["id"]][0]],
            "reason": judged[summary["id"]][1],
        }
        for summary in serialize.development_summaries(conn, ids)
    ]


# --- personalised intelligence -------------------------------------------------------------


def _replacement(record: Record, development: dict) -> tuple[str, None] | None:
    """A newer model in the same category as one you use, with a sourced result on a shared benchmark."""
    if development["kind"] != "model_release":
        return None
    conn = record.conn

    def model(value: str):
        return conn.execute(
            "SELECT id, name, release_date, categories_json FROM models WHERE id=? OR lower(name)=lower(?)",
            (value, value),
        ).fetchone()

    mine = [row for name in record.used_models if (row := model(name))]
    for value in development["models"]:
        new = model(value)
        if not new:
            continue
        for old in mine:
            shared = set(store.loads(new["categories_json"], [])) & set(
                store.loads(old["categories_json"], [])
            )
            if new["id"] == old["id"] or not shared:
                continue
            if not (
                new["release_date"] and old["release_date"] and new["release_date"] > old["release_date"]
            ):
                continue
            result = conn.execute(
                "SELECT b.name, a.score AS new_score, o.score AS old_score, b.higher_is_better "
                "FROM benchmark_results a JOIN benchmark_results o ON o.benchmark_id=a.benchmark_id "
                "JOIN benchmarks b ON b.id=a.benchmark_id WHERE a.model_id=? AND o.model_id=?",
                (new["id"], old["id"]),
            ).fetchone()
            if result and (result["new_score"] > result["old_score"]) == bool(result["higher_is_better"]):
                return (
                    (
                        f"{new['name']} is newer than {old['name']}, which you use, with a sourced result of "
                        f"{result['new_score']:g} against {result['old_score']:g} on {result['name']}. Settings "
                        "may differ; compare before switching."
                    ),
                    None,
                )
    return None


def price_drops(conn: sqlite3.Connection) -> list[dict]:
    """Series whose latest sourced price is below the one before it."""
    series: dict[tuple, list] = {}
    for row in conn.execute("SELECT * FROM prices ORDER BY observed_at"):
        key = (row["model_name"], row["provider"], row["kind"], row["gpu"])
        series.setdefault(key, []).append(row)
    out = []
    for (model, provider, kind, gpu), rows in series.items():
        if len(rows) >= 2 and rows[-1]["price"] < rows[-2]["price"]:
            out.append(
                {
                    "model": model,
                    "provider": provider,
                    "kind": kind,
                    "gpu": gpu,
                    "old": rows[-2]["price"],
                    "new": rows[-1]["price"],
                    "at": rows[-1]["observed_at"],
                    "model_id": rows[-1]["model_id"],
                    "url": rows[-1]["source_url"],
                }
            )
    return out


def _uses_price(record: Record, drop: dict) -> str | None:
    model = next(
        (m for m in record.used_models if drop["model"] and m.lower() == drop["model"].lower()), None
    )
    if model:
        return f"a model you use ({model})"
    provider = next((p for p in record.used_providers if p.lower() == str(drop["provider"]).lower()), None)
    return f"a provider you use ({provider})" if provider else None


def _cheaper(record: Record, development: dict, drops: list[dict]) -> tuple[str, None] | None:
    if development["kind"] != "pricing":
        return None
    for drop in drops:
        uses = _uses_price(record, drop)
        named = drop["model"] and (
            _mentions(development["text"], drop["model"]) or drop["model_id"] in development["models"]
        )
        if uses and (named or development["primary_url"] == drop["url"]):
            return (
                (
                    f"Sourced price for {uses} fell from ${drop['old']:g} to ${drop['new']:g} "
                    f"({drop['kind'].replace('_', ' ')}, {drop['provider']})."
                ),
                None,
            )
    return None


def _matches(record: Record, development: dict, drops: list[dict]) -> list[tuple[str, str, dict | None]]:
    """Every (kind, reason, link) that applies to one development."""
    out: list[tuple[str, str, dict | None]] = []
    text, slugs = development["text"], set(development["concepts"]) - GENERIC
    project = record.project_for(development)
    if project:
        out.append(("affects_project", project[1], record.project_link(project[0])))
    replacement = _replacement(record, development)
    if replacement:
        out.append(("replacement_model", replacement[0], None))
    cheaper = _cheaper(record, development, drops)
    if cheaper:
        out.append(("cheaper_api", cheaper[0], None))
    if development["kind"] in ("inference", "hardware", "repo"):
        for run in record.experiments:
            used = next((run[k] for k in ("engine", "gpu") if run[k] and _mentions(text, run[k])), None)
            if used:
                out.append(
                    (
                        "better_infrastructure",
                        f"Concerns {used}, which your experiment “{run['title']}” used.",
                        store.entity_ref("experiment", run["id"], run["title"]),
                    )
                )
                break
    for problem in record.problems:
        shared = problem["concepts"] & slugs
        if shared:
            out.append(
                (
                    "related_problem",
                    (
                        f"Touches {record.names(shared)}, in a problem you recorded: "
                        f"“{analysis.clip(problem['title'], 80)}”."
                    ),
                    store.entity_ref(problem.get("type", "activity"), problem["id"], problem["title"]),
                )
            )
            break
    for run in sorted(record.experiments, key=lambda r: r["status"] == "failed"):
        precision = (run["quantisation"] or "").strip()
        method = (run["spec"].get("method") or "").strip()
        used = next(
            (
                v
                for v in (run["model_name"], method, precision)
                if v and v.lower() != "none" and _mentions(text, v)
            ),
            None,
        )
        if used:
            out.append(
                (
                    "relevant_to_experiment",
                    f"Mentions {used}, which you tested in “{run['title']}”.",
                    store.entity_ref("experiment", run["id"], run["title"]),
                )
            )
            break
    title_tokens = analysis.tokens(development["title"])
    for question in record.questions:
        if question["concept_slug"] in slugs and len(analysis.tokens(question["text"]) & title_tokens) >= 2:
            out.append(
                (
                    "answers_question",
                    f"May answer your unanswered question: “{analysis.clip(question['text'], 90)}”.",
                    store.entity_ref("conversation", question["conversation_id"], question["title"]),
                )
            )
            break
    focus = next((t for t in record.startup.get("focus", []) if _mentions(text, t)), None)
    if focus:
        name = record.startup.get("name") or "your startup"
        out.append(("affects_startup", f"Mentions {focus}, a focus area you set for {name}.", None))
    if not out and development["global_score"] >= 70 and development["personal_score"] < 30:
        out.append(("outside_interests", "Important across AI, outside your recorded interests.", None))
    return out


def personalised(conn: sqlite3.Connection, limit: int = 30) -> list[dict]:
    from server.intel import serialize

    items = developments(conn, clock.iso(clock.now() - timedelta(days=30)))
    if not items:
        return []
    record = Record(conn)
    drops = price_drops(conn)
    picked: list[tuple[int, int, str, str, str, dict | None]] = []
    for position, development in enumerate(items):
        found = sorted(_matches(record, development, drops), key=lambda m: PRIORITY.index(m[0]))[:2]
        picked += [
            (PRIORITY.index(k), position, development["id"], k, reason, link) for k, reason, link in found
        ]
    picked.sort(key=lambda p: (p[0], p[1]))
    repeats: dict[tuple, int] = {}
    kept = []
    for entry in picked:  # one problem or experiment explains at most three developments per kind
        key = (entry[3], entry[5]["id"] if entry[5] else entry[2])
        repeats[key] = repeats.get(key, 0) + 1
        if repeats[key] <= 3:
            kept.append(entry)
    picked = kept[:limit]
    summaries = {
        s["id"]: s for s in serialize.development_summaries(conn, list(dict.fromkeys(p[2] for p in picked)))
    }
    return [
        {"development": summaries[dev], "kind": kind, "reason": reason, "link": link}
        for _, _, dev, kind, reason, link in picked
        if dev in summaries
    ]


# --- knowledge freshness -----------------------------------------------------------------


def _item(
    kind: str,
    key: str,
    title: str,
    detail: str,
    context: dict,
    at: str | None,
    when: str,
    development: str | None = None,
) -> dict:
    digest = hashlib.sha256(f"{kind}|{key}|{context['id']}".encode()).hexdigest()[:16]
    return {
        "id": f"frs_{digest}",
        "kind": kind,
        "title": title,
        "detail": detail,
        "your_context": {**context, "at": at},
        "development_id": development,
        "detected_at": when,
    }


def _evaluations(record: Record) -> list[dict]:
    """Runs newest first, the ones that worked before the failed ones."""
    return sorted(record.experiments, key=lambda e: e["status"] == "failed")


def _model_updates(record: Record) -> list[dict]:
    """One entry per newer model, however many runs or catalogue rows point at it."""
    out: dict[str, dict] = {}
    for run in _evaluations(record):
        if not run["model_name"]:
            continue
        at = run["run_at"] or run["created_at"]
        for row in record.conn.execute(
            "SELECT n.id, n.name, n.release_date, n.development_id, n.first_seen_at, o.name AS old "
            "FROM models n JOIN models o ON o.id=n.previous_model_id WHERE lower(o.name)=lower(?) "
            "ORDER BY n.development_id IS NULL",
            (run["model_name"],),
        ):
            when = row["release_date"] or row["first_seen_at"]
            name = row["name"].strip().lower()
            if name not in out and when[:10] > at[:10]:
                out[name] = _item(
                    "model_updated",
                    name,
                    f"{row['name']} follows {row['old']}",
                    f"You evaluated {row['old']} on {_day(at)}; {row['name']} was released after that.",
                    store.entity_ref("experiment", run["id"], run["title"]),
                    at,
                    when,
                    row["development_id"],
                )
    return list(out.values())


def _price_updates(record: Record) -> list[dict]:
    """One entry per model (or GPU) and provider, listing every price of it that fell."""
    grouped: dict[tuple[str, str], list[dict]] = {}
    for drop in price_drops(record.conn):
        subject = drop["model"] or drop["gpu"] or "A price"
        grouped.setdefault((subject.lower(), str(drop["provider"]).lower()), []).append(drop)
    out = []
    for key, drops in grouped.items():
        first = drops[0]
        subject = first["model"] or first["gpu"] or "A price"
        uses = next((u for d in drops if (u := _uses_price(record, d))), None)
        runs = _evaluations(record)
        gpus = {d["gpu"].lower() for d in drops if d["gpu"]}
        run = next((e for e in runs if e["gpu"] and e["gpu"].lower() in gpus), None)
        if run:
            uses = f"the {run['gpu']} you ran on"
        elif uses:
            run = next(
                (e for e in runs if e["model_name"] and e["model_name"].lower() == subject.lower()), None
            )
        else:
            continue
        if run:
            context, at = store.entity_ref("experiment", run["id"], run["title"]), run["run_at"]
        else:
            context = {
                "type": "setting",
                "id": "used",
                "title": "Models and providers you use",
                "route": "/settings",
            }
            at = None
        fell = [
            f"{d['kind'].replace('_', ' ')} from ${d['old']:g} to ${d['new']:g}"
            for d in sorted(drops, key=lambda d: (d["kind"], d["gpu"] or ""))
        ]
        listed = fell[0] if len(fell) == 1 else ", ".join(fell[:-1]) + " and " + fell[-1]
        out.append(
            _item(
                "price_dropped",
                "|".join(key),
                f"{subject} is cheaper at {first['provider']}",
                f"For {uses}, sourced prices fell: {listed}.",
                context,
                at,
                max(d["at"] for d in drops),
            )
        )
    return out


def _technique_updates(record: Record) -> list[dict]:
    """Faster implementations of what you researched, and reported fixes for problems you hit."""
    conn, out = record.conn, []
    last: dict[str, sqlite3.Row] = {}
    for row in conn.execute(
        "SELECT concept_slug, source_type, source_id, at FROM evidence WHERE source_type != 'development' "
        "ORDER BY at"
    ):
        last[row["concept_slug"]] = row
    if not last and not record.problems:
        return out
    since = clock.iso(clock.now() - timedelta(days=60))
    faster: dict[str, list] = {}  # concept -> [(development, context, when you last recorded it)]
    fixes: dict[str, list] = {}  # problem wording -> [(development, problem)]
    recent = sorted(developments(conn, since), key=lambda d: d["event_at"], reverse=True)
    for development in recent:
        if development["kind"] not in ("inference", "repo", "technology", "paper", "hardware"):
            continue
        claimed = (
            development["evidence"] not in ("disputed", "rumour")
            and _FASTER.search(development["text"])
            and not _NOT_FASTER.search(development["text"])
        )
        if claimed:
            for slug in development["concepts"]:
                row = last.get(slug)
                if not row or slug in GENERIC or row["at"] >= development["event_at"]:
                    continue
                context = store.lookup_ref(conn, row["source_type"], row["source_id"])
                if context:
                    faster.setdefault(slug, []).append((development, context, row["at"]))
                    break
        if _FIXED.search(development["text"]):
            words = analysis.tokens(development["text"])
            for problem in record.problems:
                engine = problem.get("engine")
                shares = problem["concepts"] & set(development["concepts"])
                if (
                    shares
                    and (not problem["at"] or problem["at"] < development["event_at"])
                    and (
                        len(analysis.tokens(problem["title"]) & words) >= 2
                        or (engine and _mentions(development["text"], engine))
                    )
                ):
                    wording = " ".join(problem["title"].lower().split())
                    fixes.setdefault(wording, []).append((development, problem))
                    break
    for slug, reports in faster.items():
        development, context, at = reports[0]
        name = record.concepts[slug]["name"]
        out.append(
            _item(
                "faster_implementation",
                slug,
                f"A faster approach to {name} is reported",
                f"You last recorded {name} on {_day(at)}. Since then: {development['title']} "
                f"(reported; check the source).{_others(reports)}",
                context,
                at,
                development["event_at"],
                development["id"],
            )
        )
    for wording, reports in fixes.items():
        development, problem = reports[0]
        out.append(
            _item(
                "limitation_fixed",
                wording,
                "A problem you hit is reportedly addressed",
                f"You recorded “{analysis.clip(problem['title'], 90)}”. Now: {development['title']} "
                f"(reported; not verified on your setup).{_others(reports)}",
                store.entity_ref(problem.get("type", "activity"), problem["id"], problem["title"]),
                problem["at"],
                development["event_at"],
                development["id"],
            )
        )
    return out


def _others(reports: list) -> str:
    more = len(reports) - 1
    return f" {more} more report{'' if more == 1 else 's'}." if more else ""


def _paper_updates(record: Record) -> list[dict]:
    out = []
    for row in record.conn.execute(
        "SELECT r.id, r.title, r.saved_at, d.id AS dev, d.last_updated_at FROM resources r "
        "JOIN developments d ON d.id=r.development_id WHERE r.kind='paper' AND d.version > 1 "
        "AND d.last_updated_at > r.saved_at"
    ):
        out.append(
            _item(
                "paper_superseded",
                row["dev"],
                f"A saved paper has changed: {row['title']}",
                f"It was updated on {_day(row['last_updated_at'])}, after you saved it on "
                f"{_day(row['saved_at'])}.",
                store.entity_ref("resource", row["id"], row["title"]),
                row["saved_at"],
                row["last_updated_at"],
                row["dev"],
            )
        )
    return out


def _releases(record: Record) -> list[dict]:
    conn, out = record.conn, []
    watched: dict[str, tuple[dict, str]] = {}
    for project in record.projects:
        row = conn.execute(
            "SELECT created_at, started_at FROM projects WHERE id=?", (project["id"],)
        ).fetchone()
        for repo in project["repos"]:
            watched[repo.lower()] = (record.project_link(project), row["started_at"] or row["created_at"])
    for row in conn.execute(
        "SELECT id, title, url, saved_at FROM resources WHERE kind='repo' AND url IS NOT NULL"
    ):
        match = re.search(r"github\.com/([\w-]+/[\w.-]+)", row["url"])
        if match:
            watched[match[1].lower().rstrip("/")] = (
                store.entity_ref("resource", row["id"], row["title"]),
                row["saved_at"],
            )
    since = clock.iso(clock.now() - timedelta(days=30))
    for repo, (context, known_since) in watched.items():
        release = conn.execute(
            "SELECT repo_id, tag, published_at FROM releases WHERE lower(repo_id)=? AND published_at >= ? "
            "AND published_at > ? ORDER BY published_at DESC LIMIT 1",
            (repo, since, known_since),
        ).fetchone()
        if release:
            out.append(
                _item(
                    "repo_release",
                    f"{repo}|{release['tag']}",
                    f"{release['repo_id']} released {release['tag']}",
                    f"Published {_day(release['published_at'])}, for a repository in your record.",
                    context,
                    known_since,
                    release["published_at"],
                )
            )
    return out


def freshness(conn: sqlite3.Connection, limit: int = 30) -> list[dict]:
    from server.intel import serialize

    record = Record(conn)
    items = []
    for rule in (_model_updates, _technique_updates, _price_updates, _paper_updates, _releases):
        items += rule(record)
    unique = list({i["id"]: i for i in items}.values())
    unique.sort(key=lambda i: i["detected_at"], reverse=True)
    unique = unique[:limit]
    ids = list(dict.fromkeys(i["development_id"] for i in unique if i["development_id"]))
    summaries = {s["id"]: s for s in serialize.development_summaries(conn, ids)} if ids else {}
    for item in unique:
        item["development"] = summaries.get(item.pop("development_id"))
    return unique


# --- links for one development --------------------------------------------------------------


def links_for_development(conn: sqlite3.Connection, development_id: str) -> list[dict]:
    """`personal_links` items: {kind, ref: EntityRef, reason}."""
    row = conn.execute(
        "SELECT d.*, NULL AS seen_at, NULL AS explored_at, 0 AS saved FROM developments d WHERE d.id=?",
        (development_id,),
    ).fetchone()
    if not row:
        return []
    development = _development(row)
    record = Record(conn)
    out: list[dict] = []
    seen: set = set()

    def add(kind: str, ref: dict | None, reason: str) -> None:
        if ref and (kind, ref["id"]) not in seen and sum(1 for o in out if o["kind"] == kind) < 3:
            seen.add((kind, ref["id"]))
            out.append({"kind": kind, "ref": ref, "reason": reason})

    project = record.project_for(development)
    if project:
        add("project", record.project_link(project[0]), project[1])
    for run in record.experiments:
        used = next(
            (
                run[k]
                for k in ("model_name", "engine", "gpu", "quantisation")
                if run[k] and str(run[k]).lower() != "none" and _mentions(development["text"], run[k])
            ),
            None,
        )
        if used:
            add(
                "experiment",
                store.entity_ref("experiment", run["id"], run["title"]),
                f"You used {used} here.",
            )
    slugs = [s for s in development["concepts"] if s in record.concepts]
    for slug in slugs:
        concept = record.concepts[slug]
        if concept["status"] != "unexplored":
            add(
                "concept",
                store.entity_ref("concept", slug, concept["name"]),
                f"Your record shows this as {concept['status'].replace('_', ' ')}.",
            )
    specific = [s for s in slugs if s not in GENERIC]
    for slug in specific:
        for finding in conn.execute(
            "SELECT f.text, f.conversation_id, c.title FROM findings f JOIN conversations c "
            "ON c.id=f.conversation_id WHERE f.concept_slug=? AND f.status != 'rejected' "
            "AND f.kind IN ('unanswered_question','repeated_question') LIMIT 3",
            (slug,),
        ):
            add(
                "question",
                store.entity_ref("conversation", finding["conversation_id"], finding["title"]),
                f"You asked: “{analysis.clip(finding['text'], 90)}”",
            )
        for talk in conn.execute(
            "SELECT DISTINCT c.id, c.title FROM findings f JOIN conversations c ON c.id=f.conversation_id "
            f"WHERE f.concept_slug=? AND f.status != 'rejected' AND c.id NOT IN {store.SUPERSEDED} "
            "ORDER BY COALESCE(c.started_at, c.imported_at) DESC LIMIT 3",
            (slug,),
        ):
            add(
                "conversation",
                store.entity_ref("conversation", talk["id"], talk["title"]),
                f"You discussed {record.concepts[slug]['name']}.",
            )
    for item in conn.execute(
        "SELECT id, title FROM resources WHERE development_id=? OR url=?",
        (development_id, development["primary_url"]),
    ):
        add("resource", store.entity_ref("resource", item["id"], item["title"]), "Saved in your library.")
    return out
