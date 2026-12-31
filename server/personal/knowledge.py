"""Knowledge status: evidence rows in, one effective status per concept out (CONTRACT §2.4).

`project` is pure. `recompute` rebuilds every derived evidence row from the records that
still exist, so deleting or correcting a record always corrects the numbers.

Evidence ids starting `evd_` are derived and rebuilt; ids starting `evo_` were entered by
the owner and survive until the owner (or the record they cite) is deleted.
"""

from __future__ import annotations

import hashlib
import sqlite3

from server import clock, search
from server.errors import ApiError
from server.ids import new_id
from server.personal import store
from server.personal.experiments_math import concepts_of

STATUSES = (
    "unexplored",
    "encountered",
    "explored",
    "understood",
    "applied",
    "implemented",
    "verified",
    "needs_attention",
)
LEVEL = {name: rank for rank, name in enumerate(STATUSES[:7])}

# Inferred kinds where the owner did something (asked, discussed, read): reaches `explored`.
# Every other inferred kind (an AI mention, a saved or seen item) reaches `encountered`.
ENGAGED = frozenset(
    [
        "discussed",
        "asked",
        "researched",
        "used_in_own_words",
        "insight",
        "verified_answer",
        "explored_development",
        "read",
        "studied",
        "logged",
        "attempted",
        "struggle",
        "misunderstanding",
        "repeated_question",
        "unanswered_question",
    ]
)
CONFUSED = frozenset(("struggle", "misunderstanding", "self_reported_confusion"))
UNRESOLVED = frozenset(("repeated_question", "unanswered_question"))
QUESTIONS = frozenset(("asked",))
# Evidence that the confusion may be over. A mere mention or another question is not.
RECOVERED = frozenset(("self_report", "used_in_own_words", "insight", "verified_answer"))


def project(rows: list[dict], owner_status: str | None = None) -> dict:
    """Effective status and the readable rule trace behind it."""
    inferred = [r for r in rows if r["strength"] == "inferred"]
    own = [r for r in rows if r["strength"] == "self_reported"]
    shown = [r for r in rows if r["strength"] == "demonstrated"]
    status, trace = "unexplored", []

    def raise_to(level: str, why: str) -> None:
        nonlocal status
        trace.append(why)
        if LEVEL[level] > LEVEL[status]:
            status = level

    if inferred:
        engaged = [r for r in inferred if r["kind"] in ENGAGED]
        if engaged:
            raise_to(
                "explored",
                f"{_count(engaged, 'record')} of you asking about, discussing or reading it "
                "→ explored (inferred familiarity, not proof of understanding).",
            )
        else:
            raise_to(
                "encountered",
                f"{_count(inferred, 'record')} where it only appeared (for example in an AI answer) "
                "→ encountered.",
            )
    claims = [r for r in own if r["kind"] in ("self_report", "understood")]
    if claims:
        raise_to(
            "understood", f"You reported understanding it on {_day(claims)} → understood (self-reported)."
        )
    for level, kinds in (
        ("applied", ("applied",)),
        ("implemented", ("implemented",)),
        ("verified", ("verified",)),
    ):
        hits = [r for r in shown if r["kind"] in kinds]
        if hits:
            raise_to(level, f"{_count(hits, 'record')} of work marked {level} → {level} (demonstrated).")
    other = [r for r in shown if r["kind"] not in ("applied", "implemented", "verified")]
    if other:
        raise_to("applied", f"{_count(other, 'record')} of your recorded work → applied (demonstrated).")

    recovered = max(
        (r["at"] for r in rows if r["kind"] in RECOVERED or r["strength"] == "demonstrated"), default=""
    )
    confused = [r for r in rows if r["kind"] in CONFUSED and r["at"] > recovered]
    unresolved = [r for r in rows if r["kind"] in UNRESOLVED and r["at"] > recovered]
    if confused or len(unresolved) >= 2:
        newer = confused or unresolved
        trace.append(
            f"{_count(newer, 'record')} of confusion or unresolved questions, latest {_day(newer)}, newer "
            "than any positive evidence → needs attention."
        )
        status = "needs_attention"

    source = "derived"
    if owner_status:
        trace.append(
            f"You set the status to {owner_status.replace('_', ' ')}; your choice overrides the rules."
        )
        status, source = owner_status, "owner"
    if not trace:
        trace.append("No record of this concept yet → unexplored.")

    stamps = sorted(r["at"] for r in rows)
    return {
        "status": status,
        "status_source": source,
        "status_explanation": trace,
        "self_reported": bool(claims),
        "mentions": len({(r["source_type"], r["source_id"]) for r in inferred + shown}),
        "questions": sum(1 for r in rows if r["kind"] in QUESTIONS or r["kind"] == "repeated_question"),
        "confusions": sum(1 for r in rows if r["kind"] in CONFUSED),
        "applied": sum(1 for r in shown if r["kind"] != "implemented"),
        "implemented": sum(1 for r in shown if r["kind"] == "implemented"),
        "demonstrated": len(shown),
        "first_seen_at": stamps[0] if stamps else None,
        "last_seen_at": stamps[-1] if stamps else None,
    }


def _count(rows: list[dict], word: str) -> str:
    return f"{len(rows)} {word}{'' if len(rows) == 1 else 's'}"


def _day(rows: list[dict]) -> str:
    return max(r["at"] for r in rows)[:10]


# --- derived evidence --------------------------------------------------------------


def _derived(conn: sqlite3.Connection):
    """Yield (slug, strength, kind, source_type, source_id, at, note, finding_id)."""
    matcher = store.matcher_for(conn)

    rows = conn.execute(
        "SELECT f.id, f.kind, f.concept_slug, f.basis, f.text, c.id AS cid, c.title, "
        "COALESCE(c.started_at, c.imported_at) AS at FROM findings f "
        "JOIN conversations c ON c.id=f.conversation_id "
        "WHERE f.status != 'rejected' AND f.concept_slug IS NOT NULL "
        f"AND c.id NOT IN {store.SUPERSEDED}"
    )
    by_finding = {
        "question": "asked",
        "repeated_question": "repeated_question",
        "unanswered_question": "unanswered_question",
        "struggle": "struggle",
        "misunderstanding": "misunderstanding",
        "familiar_concept": "used_in_own_words",
        "independent_insight": "insight",
        "verified_suggestion": "verified_answer",
        "research": "researched",
        "decision": "discussed",
        "idea": "discussed",
        "follow_up": "discussed",
    }
    for row in rows:
        if row["kind"] == "concept_mention":
            kind = "discussed" if row["basis"].startswith(("mention.you", "owner.")) else "ai_mention"
            note = f"In “{row['title']}”"
        else:
            kind = by_finding.get(row["kind"])
            note = row["text"]
        if kind:
            yield (
                row["concept_slug"],
                "inferred",
                kind,
                "conversation",
                row["cid"],
                row["at"],
                note,
                row["id"],
            )

    for row in conn.execute("SELECT * FROM activities WHERE source='manual'"):
        if row["kind"] == "built":
            strength, kind = "demonstrated", "implemented"
        elif row["kind"] in ("worked", "experimented", "solved"):
            strength, kind = "demonstrated", "applied"
        elif row["kind"] in ("researched", "studied"):
            strength, kind = "inferred", "studied"
        else:
            strength, kind = "inferred", "logged"
        # The real time when logged on the day itself; midday for a back-dated entry.
        same_day = store.day_of(conn, row["created_at"]) == row["day"]
        at = row["created_at"] if same_day else f"{row['day']}T12:00:00Z"
        for slug in store.loads(row["concepts_json"], []):
            yield slug, strength, kind, "activity", row["id"], at, row["title"], None

    for row in conn.execute("SELECT * FROM experiments"):
        run = dict(row)
        run["spec_decoding"] = store.loads(row["spec_decoding_json"], None)
        at = row["run_at"] or row["created_at"]
        ran = row["status"] != "failed"
        for slug in concepts_of(run):
            yield (
                slug,
                "demonstrated" if ran else "inferred",
                "applied" if ran else "attempted",
                "experiment",
                row["id"],
                at,
                row["title"],
                None,
            )

    for row in conn.execute("SELECT * FROM projects"):
        pid, at = row["id"], row["last_activity_at"] or row["started_at"] or row["created_at"]
        worked = (
            row["status"] != "idea"
            and conn.execute(
                "SELECT EXISTS(SELECT 1 FROM project_commits WHERE project_id=:p) "
                "OR EXISTS(SELECT 1 FROM experiments WHERE project_id=:p AND status != 'failed') "
                "OR EXISTS(SELECT 1 FROM activities WHERE project_id=:p AND source='manual' "
                "AND kind IN ('built','worked','experimented','solved'))",
                {"p": pid},
            ).fetchone()[0]
        )
        for name in store.loads(row["technologies_json"], []):
            for slug in matcher.match(name):
                yield (
                    slug,
                    "demonstrated" if worked else "inferred",
                    "implemented" if worked else "logged",
                    "project",
                    pid,
                    at,
                    f"{name} is a technology of {row['name']}",
                    None,
                )
        for event in conn.execute("SELECT at, title, details FROM project_events WHERE project_id=?", (pid,)):
            for slug in matcher.match(f"{event['title']}\n{event['details'] or ''}"):
                yield slug, "inferred", "logged", "project", pid, event["at"], event["title"], None
        # A public repository has other authors, so a commit message never demonstrates anything.
        for commit in conn.execute(
            "SELECT message, committed_at FROM project_commits WHERE project_id=?", (pid,)
        ):
            for slug in matcher.match(commit["message"]):
                yield (
                    slug,
                    "inferred",
                    "logged",
                    "project",
                    pid,
                    commit["committed_at"],
                    commit["message"],
                    None,
                )

    for row in conn.execute("SELECT * FROM resources"):
        kind = "read" if row["read_status"] in ("read", "reading") else "saved"
        at = row["read_at"] or row["saved_at"]
        for slug in store.loads(row["concepts_json"], []):
            yield slug, "inferred", kind, "resource", row["id"], at, row["title"], None

    marked = conn.execute(
        "SELECT d.id, d.title, d.concepts_json, m.saved, m.seen_at, m.explored_at, m.updated_at FROM marks m "
        "JOIN developments d ON d.id=m.entity_id WHERE m.entity_type='development' "
        "AND (m.explored_at IS NOT NULL OR m.seen_at IS NOT NULL OR m.saved=1)"
    )
    for row in marked:
        if row["explored_at"]:
            kind, at = "explored_development", row["explored_at"]
        elif row["seen_at"]:
            kind, at = "seen_development", row["seen_at"]
        else:
            kind, at = "saved", row["updated_at"]
        for slug in store.loads(row["concepts_json"], []):
            yield slug, "inferred", kind, "development", row["id"], at, row["title"], None


# Which evidence kind a development's marks imply right now.
_MARKED = (
    "SELECT m.entity_id AS id, j.value AS slug, CASE WHEN m.explored_at IS NOT NULL THEN "
    "'explored_development' WHEN m.seen_at IS NOT NULL THEN 'seen_development' ELSE 'saved' END AS kind "
    "FROM marks m JOIN developments d ON d.id=m.entity_id, json_each(d.concepts_json) j "
    "WHERE m.entity_type='development' AND (m.explored_at IS NOT NULL OR m.seen_at IS NOT NULL OR m.saved=1) "
    "AND j.value IN (SELECT slug FROM concepts)"
)
_HELD = (
    "SELECT source_id, concept_slug, kind FROM evidence WHERE source_type='development' AND id LIKE 'evd%'"
)


def sync_marks(conn: sqlite3.Connection) -> None:
    """Marks and developments belong to the platform, which does not call us when they change.

    Recompute only when what they imply differs from the evidence held.
    """
    store.ensure_concepts(conn)
    differs = conn.execute(
        f"SELECT EXISTS(SELECT id, slug, kind FROM ({_MARKED}) EXCEPT {_HELD}) "
        f"OR EXISTS({_HELD} EXCEPT SELECT id, slug, kind FROM ({_MARKED}))"
    ).fetchone()[0]
    if differs:
        recompute(conn)


def recompute(conn: sqlite3.Connection) -> None:
    """Rebuild derived evidence and every concept state.

    ponytail: a full rebuild on each write; make it incremental if it passes ~200 ms.
    """
    store.ensure_concepts(conn)
    known = {r[0] for r in conn.execute("SELECT slug FROM concepts")}
    conn.execute("DELETE FROM evidence WHERE substr(id, 1, 4) = 'evd_'")
    for slug, strength, kind, source_type, source_id, at, note, finding_id in list(_derived(conn)):
        if slug not in known:
            continue
        key = f"{slug}|{strength}|{kind}|{source_type}|{source_id}|{finding_id}|{at}|{note}"
        conn.execute(
            "INSERT OR IGNORE INTO evidence(id, concept_slug, strength, kind, source_type, source_id, at, "
            "note, finding_id) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                "evd_" + hashlib.sha256(key.encode()).hexdigest()[:24],
                slug,
                strength,
                kind,
                source_type,
                source_id,
                at,
                (note or "")[:300],
                finding_id,
            ),
        )
    _project_all(conn)


def _project_all(conn: sqlite3.Connection) -> None:
    evidence: dict[str, list[dict]] = {}
    for row in conn.execute("SELECT * FROM evidence"):
        evidence.setdefault(row["concept_slug"], []).append(dict(row))
    overrides = dict(
        conn.execute("SELECT slug, owner_status FROM concept_state WHERE owner_status IS NOT NULL").fetchall()
    )
    conn.execute("DELETE FROM concept_state")
    stamp = clock.now_iso()
    for slug in {*evidence, *overrides}:
        state = project(evidence.get(slug, []), overrides.get(slug))
        conn.execute(
            "INSERT INTO concept_state(slug, status, status_source, owner_status, self_reported, mentions, "
            "questions, confusions, applied, implemented, demonstrated, first_seen_at, last_seen_at, "
            "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                slug,
                state["status"],
                state["status_source"],
                overrides.get(slug),
                int(state["self_reported"]),
                state["mentions"],
                state["questions"],
                state["confusions"],
                state["applied"],
                state["implemented"],
                state["demonstrated"],
                state["first_seen_at"],
                state["last_seen_at"],
                stamp,
            ),
        )


# --- API views ---------------------------------------------------------------------


def summary(concept: dict, counts: dict, in_curriculum: bool) -> dict:
    return {
        "slug": concept["slug"],
        "name": concept["name"],
        "domain": concept["domain"],
        "parent": concept["parent_slug"],
        "status": concept["status"],
        "status_source": concept["status_source"],
        "evidence_counts": counts.get(concept["slug"], {}),
        "mentions": concept["mentions"],
        "questions": concept["questions"],
        "confusions": concept["confusions"],
        "last_seen_at": concept["last_seen_at"],
        "in_curriculum": in_curriculum,
        "importance": concept["importance"],
        "prerequisite_slugs": concept["prerequisites"],
    }


def evidence_counts(conn: sqlite3.Connection) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for slug, strength, number in conn.execute(
        "SELECT concept_slug, strength, count(*) FROM evidence GROUP BY concept_slug, strength"
    ):
        out.setdefault(slug, {})[strength] = number
    return out


def list_concepts(
    conn: sqlite3.Connection,
    *,
    domain: str | None = None,
    status: str | None = None,
    q: str | None = None,
    curriculum_only: bool = False,
) -> list[dict]:
    concepts = store.concept_map(conn)
    selected = set(store.curriculum(conn, concepts))
    counts = evidence_counts(conn)
    needle = (q or "").strip().lower()
    out = []
    for slug, concept in concepts.items():
        if domain and concept["domain"] != domain:
            continue
        if status and concept["status"] != status:
            continue
        if curriculum_only and slug not in selected:
            continue
        if needle and not any(
            needle in text.lower() for text in [concept["name"], slug, *concept["aliases"]]
        ):
            continue
        out.append(summary(concept, counts, slug in selected))
    return out


def domains(conn: sqlite3.Connection) -> list[dict]:
    from server import taxonomy

    concepts = store.concept_map(conn)
    out = []
    for domain in taxonomy.domains():
        mine = [c for c in concepts.values() if c["domain"] == domain["id"]]
        by_status = dict.fromkeys(STATUSES, 0)
        for concept in mine:
            by_status[concept["status"]] += 1
        out.append(
            {
                "id": domain["id"],
                "name": domain["name"],
                "concept_count": len(mine),
                "by_status": by_status,
                "demonstrated": {"count": sum(1 for c in mine if c["demonstrated"]), "of": len(mine)},
                "last_activity_at": max((c["last_seen_at"] or "" for c in mine), default="") or None,
            }
        )
    return out


def detail(conn: sqlite3.Connection, slug: str) -> dict:
    concepts = store.concept_map(conn)
    concept = concepts.get(slug)
    if not concept:
        raise ApiError(404, "not_found", "No such concept.")
    rows = [
        dict(r) for r in conn.execute("SELECT * FROM evidence WHERE concept_slug=? ORDER BY at DESC", (slug,))
    ]
    state = project(rows, _owner_status(conn, slug))
    selected = set(store.curriculum(conn, concepts))
    items = [
        {
            "id": row["id"],
            "strength": row["strength"],
            "kind": row["kind"],
            "at": row["at"],
            "note": row["note"],
            "source": store.lookup_ref(conn, row["source_type"], row["source_id"]),
        }
        for row in rows[:100]
    ]
    out = summary(concept, evidence_counts(conn), slug in selected)
    out.update(
        description=concept["description"],
        aliases=concept["aliases"],
        prerequisites=store.concept_refs(conn, concept["prerequisites"], concepts),
        dependents=store.concept_refs(
            conn, [s for s, c in concepts.items() if slug in c["prerequisites"]], concepts
        ),
        children=store.concept_refs(
            conn, [s for s, c in concepts.items() if c["parent_slug"] == slug], concepts
        ),
        evidence=items,
        status_explanation=state["status_explanation"],
        open_questions=_open_questions(conn, slug, concepts),
        related_developments=_related(conn, slug),
    )
    return out


def _open_questions(conn: sqlite3.Connection, slug: str, concepts: dict) -> list[dict]:
    from server.personal import conversations

    rows = conn.execute(
        "SELECT * FROM findings WHERE concept_slug=? AND status != 'rejected' "
        "AND kind IN ('unanswered_question','repeated_question') ORDER BY created_at DESC LIMIT 20",
        (slug,),
    )
    return [conversations.finding_shape(row, concepts) for row in rows]


def _related(conn: sqlite3.Connection, slug: str) -> list[dict]:
    from server.intel import serialize

    ids = [
        r[0]
        for r in conn.execute(
            "SELECT d.id FROM developments d, json_each(d.concepts_json) j WHERE j.value=? "
            "AND d.status='active' ORDER BY d.event_at DESC LIMIT 6",
            (slug,),
        )
    ]
    return serialize.development_summaries(conn, ids) if ids else []


def _owner_status(conn: sqlite3.Connection, slug: str) -> str | None:
    row = conn.execute("SELECT owner_status FROM concept_state WHERE slug=?", (slug,)).fetchone()
    return row[0] if row else None


def _require(conn: sqlite3.Connection, slug: str) -> sqlite3.Row:
    store.ensure_concepts(conn)
    row = conn.execute("SELECT * FROM concepts WHERE slug=?", (slug,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "No such concept.")
    return row


def _owner_evidence(conn, slug, strength, kind, source_type, source_id, note) -> None:
    conn.execute(
        "INSERT INTO evidence(id, concept_slug, strength, kind, source_type, source_id, at, note) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (new_id("evo"), slug, strength, kind, source_type, source_id, clock.now_iso(), note),
    )


def update(conn: sqlite3.Connection, slug: str, patch: dict) -> dict:
    """`patch` holds only the fields the owner sent."""
    _require(conn, slug)
    if "owner_status" in patch:
        conn.execute(
            "INSERT INTO concept_state(slug, owner_status, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(slug) DO UPDATE SET owner_status=excluded.owner_status",
            (slug, patch["owner_status"], clock.now_iso()),
        )
    report = patch.get("self_report")
    if report:
        conn.execute(
            "DELETE FROM evidence WHERE concept_slug=? AND source_type='owner' "
            "AND kind IN ('self_report','self_reported_confusion')",
            (slug,),
        )
        _owner_evidence(
            conn,
            slug,
            "self_reported",
            "self_report" if report["understood"] else "self_reported_confusion",
            "owner",
            None,
            report.get("note"),
        )
    if patch.get("in_curriculum") is not None:
        _set_curriculum(conn, slug, patch["in_curriculum"])
    recompute(conn)
    return detail(conn, slug)


def _set_curriculum(conn: sqlite3.Connection, slug: str, selected: bool) -> None:
    from server import settings_store

    chosen = settings_store.value(conn, "curriculum")
    conn.execute("UPDATE concepts SET in_curriculum=? WHERE slug=?", (int(selected), slug))
    if chosen:
        chosen = [s for s in chosen if s != slug] + ([slug] if selected else [])
        settings_store.update(conn, {"curriculum": chosen})


def add_evidence(conn: sqlite3.Connection, body: dict) -> dict:
    slug = body["slug"]
    _require(conn, slug)
    source_type, source_id = body.get("source_type") or "owner", body.get("source_id")
    if source_type != "owner" and not store.lookup_ref(conn, source_type, source_id):
        raise ApiError(
            422, "invalid", "The linked record does not exist.", fields={"source_id": "Not found."}
        )
    strength, kind = body["strength"], body["kind"].strip()
    if strength == "demonstrated" and source_type == "owner" and not (body.get("note") or "").strip():
        raise ApiError(
            422,
            "invalid",
            "Demonstrated evidence needs a linked record or a note saying what you did.",
            fields={"note": "Describe the work, or link an experiment or project."},
        )
    _owner_evidence(conn, slug, strength, kind, source_type, source_id, body.get("note"))
    recompute(conn)
    return detail(conn, slug)


def create_concept(conn: sqlite3.Connection, body: dict) -> dict:
    import re

    from server import taxonomy

    store.ensure_concepts(conn)
    name = " ".join(body["name"].split())
    slug = body.get("slug") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80]
    if not slug:
        raise ApiError(422, "invalid", "Use a name with letters or numbers.", fields={"name": "Invalid."})
    if body["domain"] not in {d["id"] for d in taxonomy.domains()}:
        raise ApiError(422, "invalid", "Choose one of the 14 domains.", fields={"domain": "Unknown domain."})
    if conn.execute("SELECT 1 FROM concepts WHERE slug=?", (slug,)).fetchone():
        raise ApiError(409, "conflict", "A concept with that name already exists.")
    if (
        body.get("parent")
        and not conn.execute("SELECT 1 FROM concepts WHERE slug=?", (body["parent"],)).fetchone()
    ):
        raise ApiError(422, "invalid", "The parent concept does not exist.", fields={"parent": "Not found."})
    aliases = list(dict.fromkeys([name, *[a.strip() for a in body.get("aliases", []) if a.strip()]]))[:20]
    conn.execute(
        "INSERT INTO concepts(slug, name, domain, parent_slug, aliases_json, prerequisites_json, importance, "
        "in_curriculum, description, custom) VALUES (?,?,?,?,?,'[]',?,?,?,1)",
        (
            slug,
            name,
            body["domain"],
            body.get("parent"),
            store.dumps(aliases),
            body.get("importance", "useful"),
            int(bool(body.get("in_curriculum"))),
            body.get("description"),
        ),
    )
    if body.get("in_curriculum"):
        _set_curriculum(conn, slug, True)
    search.upsert(
        conn, "concept", slug, name, body.get("description"), aliases, None, search.route_for("concept", slug)
    )
    return detail(conn, slug)
