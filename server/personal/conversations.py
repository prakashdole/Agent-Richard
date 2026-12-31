"""Stored conversations, their findings, and the activities they produce."""

from __future__ import annotations

import sqlite3

from server import clock, search
from server.errors import ApiError
from server.ids import new_id
from server.personal import activities, knowledge, redaction, store

DELEGATIONS = ("research", "planning", "coding", "debugging", "writing", "other")


def finding_shape(row: sqlite3.Row, concepts: dict) -> dict:
    concept = concepts.get(row["concept_slug"])
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "kind": row["kind"],
        "text": row["text"],
        "concept": store.ref(concept) if concept else None,
        "turn_idxs": store.loads(row["turn_idxs_json"], []),
        "confidence": row["confidence"],
        "status": row["status"],
        "delegation": row["delegation"],
        "basis": row["basis"],
        "created_at": row["created_at"],
    }


# --- derived records -------------------------------------------------------------------


def index(conn: sqlite3.Connection, conversation_id: str) -> None:
    row = conn.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
    if not row:
        return
    body = "\n".join(
        r[0]
        for r in conn.execute("SELECT text FROM turns WHERE conversation_id=? ORDER BY idx", (row["id"],))
    )
    day = store.day_of(conn, row["started_at"] or row["imported_at"])
    search.upsert(
        conn,
        "conversation",
        row["id"],
        row["title"],
        body,
        [row["origin"], row["model"] or "", row["subject"] or ""],
        day,
        search.route_for("conversation", row["id"]),
    )


def index_finding(conn: sqlite3.Connection, finding_id: str) -> None:
    row = conn.execute("SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
    if not row or row["status"] == "rejected" or row["kind"] in ("concept_mention", "topic", "new_concept"):
        search.delete(conn, "finding", finding_id)
        return
    search.upsert(
        conn,
        "finding",
        finding_id,
        row["kind"].replace("_", " "),
        row["text"],
        [row["concept_slug"] or ""],
        store.day_of(conn, row["created_at"]),
        search.route_for("conversation", row["conversation_id"]),
    )


def make_activities(conn: sqlite3.Connection, conversation_id: str, problems: list[dict]) -> None:
    """The day's activities shown by one imported conversation. Each is created once."""
    row = conn.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
    day = min(store.day_of(conn, row["started_at"] or row["imported_at"]), store.today(conn))
    ref = f"conversation:{conversation_id}"
    findings = [
        dict(f)
        for f in conn.execute(
            "SELECT * FROM findings WHERE conversation_id=? AND status != 'rejected' ORDER BY rowid",
            (conversation_id,),
        )
    ]

    def add(kind: str, title: str, key: str, concepts=(), state=None) -> None:
        activities.add(
            conn,
            kind=kind,
            title=title,
            day=day,
            concepts=[c for c in concepts if c],
            source="conversation",
            source_ref=ref,
            ai_assisted="some",
            state=state,
            project_id=row["project_id"],
            auto_key=f"{ref}:{key}",
        )

    asked = [f for f in findings if f["kind"] in ("question", "research")]
    if asked:
        researched = any(f["kind"] == "research" for f in findings)
        add(
            "researched" if researched else "studied",
            f"{'Researched' if researched else 'Studied'} with AI: {row['title']}",
            "questions",
            [f["concept_slug"] for f in asked],
        )
    for finding in findings:
        if finding["kind"] == "decision":
            add("decision", finding["text"], f"finding:{finding['id']}", [finding["concept_slug"]])
        elif finding["kind"] == "follow_up":
            add("unfinished", finding["text"], f"finding:{finding['id']}", [finding["concept_slug"]], "open")
    fresh = [f for f in findings if f["kind"] == "new_concept"]
    if fresh:
        add(
            "concept",
            "New concepts: " + ", ".join(f["text"] for f in fresh[:6]),
            "new-concepts",
            [f["concept_slug"] for f in fresh],
        )
    for number, problem in enumerate(problems[:3]):
        add(
            "problem",
            problem["text"],
            f"problem:{number}",
            problem.get("concepts", []),
            "done" if problem["solved"] else "open",
        )
        if problem["solved"]:
            add("solved", f"Solved: {problem['text']}", f"solved:{number}", problem.get("concepts", []))


def _sync_finding_activity(conn: sqlite3.Connection, finding: sqlite3.Row) -> None:
    """A rejected finding removes its activity; a corrected one retitles it."""
    key = f"conversation:{finding['conversation_id']}:finding:{finding['id']}"
    row = conn.execute("SELECT id, owner_edited FROM activities WHERE auto_key=?", (key,)).fetchone()
    wanted = {"decision": "decision", "follow_up": "unfinished"}.get(finding["kind"])
    if row and (finding["status"] == "rejected" or not wanted):
        activities.remove(conn, "id=?", (row["id"],))
    elif row and not row["owner_edited"]:
        conn.execute(
            "UPDATE activities SET kind=?, title=?, concepts_json=?, updated_at=? WHERE id=?",
            (
                wanted,
                finding["text"][:200],
                store.dumps([finding["concept_slug"]] if finding["concept_slug"] else []),
                clock.now_iso(),
                row["id"],
            ),
        )
        activities.index(conn, row["id"])


def _prune_activities(conn: sqlite3.Connection, conversation_id: str) -> None:
    """Drop summary activities whose every supporting finding has been rejected."""
    ref = f"conversation:{conversation_id}"
    for key, kinds in (("questions", ("question", "research")), ("new-concepts", ("new_concept",))):
        left = conn.execute(
            f"SELECT 1 FROM findings WHERE conversation_id=? AND status != 'rejected' AND kind IN "
            f"({','.join('?' * len(kinds))})",
            (conversation_id, *kinds),
        ).fetchone()
        if not left:
            activities.remove(conn, "auto_key=? AND owner_edited=0", (f"{ref}:{key}",))


# --- conversations -----------------------------------------------------------------------


def _summaries(conn: sqlite3.Connection, rows: list[sqlite3.Row], concepts: dict) -> list[dict]:
    out = []
    for row in rows:
        counts = dict(
            conn.execute(
                "SELECT kind, count(*) FROM findings WHERE conversation_id=? AND status != 'rejected' "
                "GROUP BY kind",
                (row["id"],),
            ).fetchall()
        )
        slugs = [
            r[0]
            for r in conn.execute(
                "SELECT concept_slug FROM findings WHERE conversation_id=? AND kind='concept_mention' "
                "AND status != 'rejected' ORDER BY rowid LIMIT 8",
                (row["id"],),
            )
        ]
        out.append(
            {
                "id": row["id"],
                "origin": row["origin"],
                "model": row["model"],
                "title": row["title"],
                "started_at": row["started_at"],
                "imported_at": row["imported_at"],
                "turn_count": row["turn_count"],
                "subject": row["subject"],
                "concepts": store.concept_refs(conn, slugs, concepts),
                "finding_counts": counts,
                "project": store.project_ref(conn, row["project_id"]),
            }
        )
    return out


def listing(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    origin: str | None = None,
    model: str | None = None,
    subject: str | None = None,
    topic: str | None = None,
    project: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    where, args = [f"id NOT IN {store.SUPERSEDED}"], []
    for column, value in (
        ("origin", origin),
        ("model", model),
        ("subject", subject),
        ("project_id", project),
    ):
        if value:
            where.append(f"{column}=?")
            args.append(value)
    low, high = store.utc_range(conn, start, end)
    if low:
        where.append("COALESCE(started_at, imported_at) >= ?")
        args.append(low)
    if high:
        where.append("COALESCE(started_at, imported_at) < ?")
        args.append(high)
    if topic:
        where.append(
            "EXISTS (SELECT 1 FROM findings f WHERE f.conversation_id=conversations.id AND f.concept_slug=? "
            "AND f.status != 'rejected')"
        )
        args.append(topic)
    if q:
        expression = search.match_expression(q)
        if expression is None:
            return [], 0
        where.append(
            "id IN (SELECT entity_id FROM search_index WHERE search_index MATCH ? AND "
            "entity_type='conversation')"
        )
        args.append(expression)
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT count(*) FROM conversations WHERE {clause}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM conversations WHERE {clause} "
        "ORDER BY COALESCE(started_at, imported_at) DESC, id DESC LIMIT ? OFFSET ?",
        [*args, limit, offset],
    ).fetchall()
    return _summaries(conn, rows, store.concept_map(conn)), total


def _require(conn: sqlite3.Connection, conversation_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "No such conversation.")
    return row


def detail(conn: sqlite3.Connection, conversation_id: str) -> dict:
    row = _require(conn, conversation_id)
    concepts = store.concept_map(conn)
    out = _summaries(conn, [row], concepts)[0]
    out["turns"] = [
        dict(r)
        for r in conn.execute(
            "SELECT idx, role, text FROM turns WHERE conversation_id=? ORDER BY idx", (conversation_id,)
        )
    ]
    out["findings"] = [
        finding_shape(r, concepts)
        for r in conn.execute(
            "SELECT * FROM findings WHERE conversation_id=? ORDER BY rowid", (conversation_id,)
        )
    ]
    # Follow revision links both ways to list every version of this conversation.
    chain = [
        dict(r)
        for r in conn.execute(
            "WITH RECURSIVE up(id) AS (SELECT ? UNION SELECT c.revision_of FROM conversations c JOIN up "
            "ON c.id=up.id WHERE c.revision_of IS NOT NULL), family(id) AS (SELECT id FROM up UNION "
            "SELECT c.id FROM conversations c JOIN family f ON c.revision_of=f.id) "
            "SELECT id, imported_at FROM conversations WHERE id IN (SELECT id FROM family) AND id != ? "
            "ORDER BY imported_at",
            (conversation_id, conversation_id),
        )
    ]
    out["revisions"] = chain
    return out


def update(conn: sqlite3.Connection, conversation_id: str, patch: dict) -> dict:
    from server import taxonomy

    _require(conn, conversation_id)
    columns = {}
    for key, value in patch.items():
        if key in ("title", "origin") and value is None:
            continue
        if key == "title":
            value = redaction.redact(value.strip())
        if key == "project_id" and value and not store.project_ref(conn, value):
            raise ApiError(
                422, "invalid", "That project does not exist.", fields={"project_id": "Not found."}
            )
        if key == "subject" and value and value not in {d["id"] for d in taxonomy.domains()}:
            raise ApiError(422, "invalid", "Choose one of the 14 domains.", fields={"subject": "Unknown."})
        columns[key] = value
    if columns:
        sets = ", ".join(f"{name}=?" for name in columns)
        conn.execute(f"UPDATE conversations SET {sets} WHERE id=?", (*columns.values(), conversation_id))
        if "project_id" in columns:
            conn.execute(
                "UPDATE activities SET project_id=? WHERE source_ref=? AND owner_edited=0",
                (columns["project_id"], f"conversation:{conversation_id}"),
            )
            activities.touch_project(conn, columns["project_id"])
        index(conn, conversation_id)
    return detail(conn, conversation_id)


def delete_rows(conn: sqlite3.Connection, conversation_id: str) -> dict[str, int]:
    """Remove one conversation and everything derived from it, without recomputing."""
    findings = [
        r[0] for r in conn.execute("SELECT id FROM findings WHERE conversation_id=?", (conversation_id,))
    ]
    for finding_id in findings:
        search.delete(conn, "finding", finding_id)
    search.delete(conn, "conversation", conversation_id)
    affected = {
        "activities": activities.remove(conn, "source_ref=?", (f"conversation:{conversation_id}",)),
        "findings": conn.execute("DELETE FROM findings WHERE conversation_id=?", (conversation_id,)).rowcount,
        "turns": conn.execute("DELETE FROM turns WHERE conversation_id=?", (conversation_id,)).rowcount,
        "evidence": conn.execute(
            "DELETE FROM evidence WHERE source_type='conversation' AND source_id=?", (conversation_id,)
        ).rowcount,
        "conversations": conn.execute("DELETE FROM conversations WHERE id=?", (conversation_id,)).rowcount,
    }
    conn.execute("UPDATE conversations SET revision_of=NULL WHERE revision_of=?", (conversation_id,))
    conn.execute("UPDATE resources SET conversation_id=NULL WHERE conversation_id=?", (conversation_id,))
    return affected


def delete(conn: sqlite3.Connection, conversation_id: str) -> dict:
    previous = _require(conn, conversation_id)["revision_of"]
    affected = delete_rows(conn, conversation_id)
    if previous:  # the older version counts again
        index(conn, previous)
        for row in conn.execute("SELECT id FROM findings WHERE conversation_id=?", (previous,)).fetchall():
            index_finding(conn, row[0])
        make_activities(conn, previous, [])
    knowledge.recompute(conn)
    # Merge the search index so deleted words do not linger in its segments.
    conn.execute("INSERT INTO search_index(search_index) VALUES ('optimize')")
    return {"deleted": True, "affected": affected}


# --- findings ---------------------------------------------------------------------------


def findings(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    topic: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    where, args = ["1"], []
    for column, value in (("f.kind", kind), ("f.status", status), ("f.concept_slug", topic)):
        if value:
            where.append(f"{column}=?")
            args.append(value)
    low, high = store.utc_range(conn, start, end)
    if low:
        where.append("COALESCE(c.started_at, c.imported_at) >= ?")
        args.append(low)
    if high:
        where.append("COALESCE(c.started_at, c.imported_at) < ?")
        args.append(high)
    where.append(f"c.id NOT IN {store.SUPERSEDED}")
    source = f"FROM findings f JOIN conversations c ON c.id=f.conversation_id WHERE {' AND '.join(where)}"
    total = conn.execute(f"SELECT count(*) {source}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT f.* {source} ORDER BY COALESCE(c.started_at, c.imported_at) DESC, f.rowid LIMIT ? OFFSET ?",
        [*args, limit, offset],
    ).fetchall()
    concepts = store.concept_map(conn)
    return [finding_shape(r, concepts) for r in rows], total


def add_finding(conn: sqlite3.Connection, body: dict) -> dict:
    """A finding the owner writes on a saved conversation."""
    conversation = _require(conn, body["conversation_id"])
    concepts = store.concept_map(conn)
    slug = body.get("concept_slug") or None
    if slug and slug not in concepts:
        raise ApiError(422, "invalid", "Unknown concept.", fields={"concept_slug": "Not found."})
    text = redaction.redact(body["text"].strip())
    if not text:
        raise ApiError(422, "invalid", "Write the finding first.", fields={"text": "Required."})
    finding_id, now = new_id("fnd"), clock.now_iso()
    turns = sorted({i for i in body.get("turn_idxs") or [] if 0 <= i < conversation["turn_count"]})
    conn.execute(
        "INSERT INTO findings(id, conversation_id, kind, text, concept_slug, turn_idxs_json, confidence, "
        "status, delegation, basis, created_at, updated_at) VALUES (?,?,?,?,?,?,'high','confirmed',?,?,?,?)",
        (
            finding_id,
            conversation["id"],
            body["kind"],
            text,
            slug,
            store.dumps(turns),
            "other" if body["kind"] == "delegated_task" else None,
            "owner.added: added by you",
            now,
            now,
        ),
    )
    index_finding(conn, finding_id)
    knowledge.recompute(conn)
    row = conn.execute("SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
    return finding_shape(row, store.concept_map(conn))


def update_finding(conn: sqlite3.Connection, finding_id: str, patch: dict) -> dict:
    row = conn.execute("SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "No such finding.")
    concepts = store.concept_map(conn)
    columns, corrected = {}, False
    for key, value in patch.items():
        if key == "concept_slug":
            if value and value not in concepts:
                raise ApiError(422, "invalid", "Unknown concept.", fields={"concept_slug": "Not found."})
        elif value is None and key != "delegation":
            continue
        if key == "text":
            value = redaction.redact(value.strip())
        if key != "status" and row[key] != value:
            corrected = True
        columns[key] = value
    if "status" not in columns and corrected:
        columns["status"] = "edited"
    if columns:
        # A re-assigned mention keeps who said it (the basis); only the concept moves.
        sets = ", ".join(f"{name}=?" for name in columns)
        conn.execute(
            f"UPDATE findings SET {sets}, updated_at=? WHERE id=?",
            (*columns.values(), clock.now_iso(), finding_id),
        )
        row = conn.execute("SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
        _sync_finding_activity(conn, row)
        _prune_activities(conn, row["conversation_id"])
        index_finding(conn, finding_id)
        knowledge.recompute(conn)
        concepts = store.concept_map(conn)
    return finding_shape(row, concepts)
