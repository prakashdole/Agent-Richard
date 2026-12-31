"""Projects, their events and public GitHub commits."""

from __future__ import annotations

import os
import re
import sqlite3

from server import clock, jobs, net, search
from server.errors import ApiError
from server.ids import new_id
from server.personal import activities, conversations, dependency, experiments, knowledge, store
from server.personal.experiments_math import concepts_of

SYNC_JOB = "project_sync"
_REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/(?!\.{1,2}$)[A-Za-z0-9_.-]{1,100}")
_EVENT_ACTIVITY = {
    "decision": "decision",
    "problem": "problem",
    "experiment": "experimented",
    "milestone": "worked",
}


def clean_repos(values: list[str]) -> list[str]:
    out = []
    for value in values:
        name = re.sub(r"^https?://(?:www\.)?github\.com/", "", value.strip()).strip("/")
        name = name.removesuffix(".git")
        if not _REPO.fullmatch(name):
            raise ApiError(
                422,
                "invalid",
                "Write repositories as owner/name.",
                fields={"repos": f"Not a repo: {value[:80]}"},
            )
        if name not in out:
            out.append(name)
    return out


def _technologies(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip()[:60] for v in values if v.strip()))


def concept_slugs(conn: sqlite3.Connection, row: sqlite3.Row, matcher) -> list[str]:
    """Concepts met through a project: technologies, experiments, activities, events, conversations."""
    pid = row["id"]
    slugs: list[str] = []
    for name in store.loads(row["technologies_json"], []):
        slugs += matcher.match(name)
    for run in conn.execute("SELECT * FROM experiments WHERE project_id=?", (pid,)):
        record = dict(run)
        record["spec_decoding"] = store.loads(run["spec_decoding_json"], None)
        slugs += concepts_of(record)
    for item in conn.execute("SELECT concepts_json FROM activities WHERE project_id=?", (pid,)):
        slugs += store.loads(item[0], [])
    for event in conn.execute("SELECT title, details FROM project_events WHERE project_id=?", (pid,)):
        slugs += matcher.match(f"{event['title']}\n{event['details'] or ''}")
    slugs += [
        r[0]
        for r in conn.execute(
            "SELECT f.concept_slug FROM findings f JOIN conversations c ON c.id=f.conversation_id "
            "WHERE c.project_id=? AND f.kind='concept_mention' AND f.status != 'rejected'",
            (pid,),
        )
    ]
    return list(dict.fromkeys(slugs))


def shape(conn: sqlite3.Connection, row: sqlite3.Row, concepts: dict, matcher) -> dict:
    pid = row["id"]
    estimate, basis = dependency.project_share(conn, pid)

    def count(sql: str) -> int:
        return conn.execute(sql, (pid,)).fetchone()[0]

    return {
        "id": pid,
        "name": row["name"],
        "status": row["status"],
        "stage": row["stage"],
        "description": row["description"],
        "technologies": store.loads(row["technologies_json"], []),
        "repos": store.loads(row["repos_json"], []),
        "started_at": row["started_at"],
        "last_activity_at": row["last_activity_at"] or None,
        "ai_share": {"estimate": estimate, "basis": basis, "owner_value": row["ai_share_owner"]},
        "concepts": store.concept_refs(conn, concept_slugs(conn, row, matcher)[:30], concepts),
        "pending_decisions": count(
            "SELECT count(*) FROM project_events WHERE project_id=? AND kind='pending_decision' "
            "AND COALESCE(state,'open')='open'"
        ),
        "open_problems": count(
            "SELECT count(*) FROM project_events WHERE project_id=? AND kind='problem' "
            "AND COALESCE(state,'open')='open'"
        ),
        "experiments": count("SELECT count(*) FROM experiments WHERE project_id=?"),
    }


def _require(conn: sqlite3.Connection, project_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "No such project.")
    return row


def listing(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    where, args = ["1"], []
    if status:
        where.append("status=?")
        args.append(status)
    if q:
        where.append("(name LIKE ? OR COALESCE(description,'') LIKE ? OR technologies_json LIKE ?)")
        args += [f"%{q}%"] * 3
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT count(*) FROM projects WHERE {clause}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM projects WHERE {clause} "
        "ORDER BY COALESCE(last_activity_at, created_at) DESC, id DESC LIMIT ? OFFSET ?",
        [*args, limit, offset],
    ).fetchall()
    concepts, matcher = store.concept_map(conn), store.matcher_for(conn)
    return [shape(conn, r, concepts, matcher) for r in rows], total


def detail(conn: sqlite3.Connection, project_id: str) -> dict:
    from server.personal import connect

    row = _require(conn, project_id)
    concepts, matcher = store.concept_map(conn), store.matcher_for(conn)
    out = shape(conn, row, concepts, matcher)
    events = [
        dict(r)
        for r in conn.execute(
            "SELECT id, at, kind, title, details, state FROM project_events WHERE project_id=? "
            "ORDER BY at DESC, rowid DESC",
            (project_id,),
        )
    ]
    runs, _ = experiments.listing(conn, project=project_id, limit=100)
    talks, _ = conversations.listing(conn, project=project_id, limit=50)
    out.update(
        events=events,
        commits=[
            dict(r)
            for r in conn.execute(
                "SELECT repo, sha, message, author, committed_at, url FROM project_commits "
                "WHERE project_id=? ORDER BY committed_at DESC LIMIT 100",
                (project_id,),
            )
        ],
        experiments_list=runs,
        conversations=talks,
        affecting=[
            item
            for item in connect.personalised(conn)
            if item["link"] and item["link"]["type"] == "project" and item["link"]["id"] == project_id
        ],
        history=[{"at": e["at"], "change": e["title"]} for e in events if e["kind"] == "status_change"],
    )
    return out


def index(conn: sqlite3.Connection, project_id: str) -> None:
    row = _require(conn, project_id)
    events = conn.execute("SELECT title, details FROM project_events WHERE project_id=?", (project_id,))
    body = "\n".join([row["description"] or "", *[f"{e['title']} {e['details'] or ''}" for e in events]])
    search.upsert(
        conn,
        "project",
        project_id,
        row["name"],
        body,
        [row["status"], *store.loads(row["technologies_json"], []), *store.loads(row["repos_json"], [])],
        store.day_of(conn, row["last_activity_at"] or row["created_at"]),
        search.route_for("project", project_id),
    )


def _insert_event(conn, project_id, kind, title, details=None, at=None, ref=None, state=None) -> str:
    event_id = new_id("evt")
    conn.execute(
        "INSERT INTO project_events(id, project_id, at, kind, title, details, ref, state) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (event_id, project_id, at or clock.now_iso(), kind, title[:300], details, ref, state),
    )
    return event_id


def _when(value: str | None, field: str) -> str | None:
    if not value:
        return None
    moment = clock.parse(value)
    if not moment:
        raise ApiError(422, "invalid", "Use a date like 2026-12-31.", fields={field: "Invalid date."})
    return clock.iso(moment)


def create(conn: sqlite3.Connection, body: dict) -> dict:
    project_id, stamp = new_id("prj"), clock.now_iso()
    started = _when(body.get("started_at"), "started_at")
    conn.execute(
        "INSERT INTO projects(id, name, status, stage, description, technologies_json, repos_json, started_at, "
        "last_activity_at, ai_share_owner, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            project_id,
            body["name"].strip(),
            body.get("status") or "active",
            body.get("stage"),
            body.get("description"),
            store.dumps(_technologies(body.get("technologies") or [])),
            store.dumps(clean_repos(body.get("repos") or [])),
            started,
            None,
            body.get("ai_share_owner"),
            stamp,
            stamp,
        ),
    )
    _insert_event(conn, project_id, "status_change", f"Created as {body.get('status') or 'active'}")
    index(conn, project_id)
    knowledge.recompute(conn)
    return detail(conn, project_id)


def update(conn: sqlite3.Connection, project_id: str, patch: dict) -> dict:
    row = _require(conn, project_id)
    columns: dict = {}
    for key, value in patch.items():
        if key in ("name", "status") and value is None:
            continue
        if key == "technologies":
            columns["technologies_json"] = store.dumps(_technologies(value or []))
        elif key == "repos":
            columns["repos_json"] = store.dumps(clean_repos(value or []))
        elif key == "started_at":
            columns[key] = _when(value, key)
        else:
            columns[key] = value.strip() if isinstance(value, str) and key == "name" else value
    if "status" in columns and columns["status"] != row["status"]:
        _insert_event(conn, project_id, "status_change", f"Status: {row['status']} → {columns['status']}")
    if "stage" in columns and columns["stage"] != row["stage"]:
        _insert_event(conn, project_id, "status_change", f"Stage: {columns['stage'] or 'not set'}")
    if columns:
        sets = ", ".join(f"{name}=?" for name in columns)
        conn.execute(
            f"UPDATE projects SET {sets}, updated_at=? WHERE id=?",
            (*columns.values(), clock.now_iso(), project_id),
        )
        index(conn, project_id)
        knowledge.recompute(conn)
    return detail(conn, project_id)


def delete_rows(conn: sqlite3.Connection, project_id: str) -> dict[str, int]:
    search.delete(conn, "project", project_id)
    affected = {
        "activities": activities.remove(conn, "project_id=? AND source='project'", (project_id,)),
        "project_events": conn.execute(
            "DELETE FROM project_events WHERE project_id=?", (project_id,)
        ).rowcount,
        "project_commits": conn.execute(
            "DELETE FROM project_commits WHERE project_id=?", (project_id,)
        ).rowcount,
        "evidence": conn.execute(
            "DELETE FROM evidence WHERE source_type='project' AND source_id=?", (project_id,)
        ).rowcount,
        "projects": conn.execute("DELETE FROM projects WHERE id=?", (project_id,)).rowcount,
    }
    # Records that only pointed at the project stay.
    for table in ("activities", "experiments", "conversations"):
        conn.execute(f"UPDATE {table} SET project_id=NULL WHERE project_id=?", (project_id,))
    return affected


def delete(conn: sqlite3.Connection, project_id: str) -> dict:
    _require(conn, project_id)
    affected = delete_rows(conn, project_id)
    knowledge.recompute(conn)
    return {"deleted": True, "affected": affected}


def _event_activity(conn: sqlite3.Connection, project_id: str, event: sqlite3.Row) -> None:
    kind = _EVENT_ACTIVITY.get(event["kind"])
    if not kind:
        return
    key = f"project:{project_id}:event:{event['id']}"
    state = (event["state"] or "open") if kind == "problem" else None
    matcher = store.matcher_for(conn)
    concepts = matcher.match(f"{event['title']}\n{event['details'] or ''}")
    row = conn.execute("SELECT id, owner_edited FROM activities WHERE auto_key=?", (key,)).fetchone()
    if not row:
        activities.add(
            conn,
            kind=kind,
            title=event["title"],
            day=min(store.day_of(conn, event["at"]), store.today(conn)),
            details=event["details"],
            project_id=project_id,
            concepts=concepts,
            source="project",
            source_ref=f"project:{project_id}",
            state=state,
            auto_key=key,
        )
    elif not row["owner_edited"]:
        conn.execute(
            "UPDATE activities SET kind=?, title=?, details=?, state=?, concepts_json=?, updated_at=? WHERE id=?",
            (
                kind,
                event["title"][:200],
                event["details"],
                state,
                store.dumps(concepts),
                clock.now_iso(),
                row["id"],
            ),
        )
        activities.index(conn, row["id"])
    if kind == "problem" and state == "done":
        activities.add(
            conn,
            kind="solved",
            title=f"Solved: {event['title']}",
            day=store.today(conn),
            project_id=project_id,
            concepts=concepts,
            source="project",
            source_ref=f"project:{project_id}",
            auto_key=f"{key}:solved",
        )


def add_event(conn: sqlite3.Connection, project_id: str, body: dict) -> dict:
    _require(conn, project_id)
    state = body.get("state") or ("open" if body["kind"] in ("problem", "pending_decision") else None)
    event_id = _insert_event(
        conn,
        project_id,
        body["kind"],
        body["title"],
        body.get("details"),
        _when(body.get("at"), "at"),
        body.get("ref"),
        state,
    )
    return _after_event(conn, project_id, event_id)


def update_event(conn: sqlite3.Connection, project_id: str, event_id: str, patch: dict) -> dict:
    _require(conn, project_id)
    if not conn.execute(
        "SELECT 1 FROM project_events WHERE id=? AND project_id=?", (event_id, project_id)
    ).fetchone():
        raise ApiError(404, "not_found", "No such project event.")
    columns = {k: v for k, v in patch.items() if not (k in ("kind", "title", "at") and v is None)}
    if "at" in columns:
        columns["at"] = _when(columns["at"], "at")
    if columns:
        sets = ", ".join(f"{name}=?" for name in columns)
        conn.execute(f"UPDATE project_events SET {sets} WHERE id=?", (*columns.values(), event_id))
    return _after_event(conn, project_id, event_id)


def _after_event(conn: sqlite3.Connection, project_id: str, event_id: str) -> dict:
    event = conn.execute("SELECT * FROM project_events WHERE id=?", (event_id,)).fetchone()
    _event_activity(conn, project_id, event)
    activities.touch_project(conn, project_id, store.day_of(conn, event["at"]))
    index(conn, project_id)
    knowledge.recompute(conn)
    return detail(conn, project_id)


# --- GitHub commits ---------------------------------------------------------------------------


def request_sync(conn: sqlite3.Connection, project_id: str) -> dict:
    row = _require(conn, project_id)
    if not store.loads(row["repos_json"], []):
        raise ApiError(
            422, "invalid", "Add a GitHub repository to the project first.", fields={"repos": "Empty."}
        )
    return {
        "job_id": jobs.enqueue(
            conn, SYNC_JOB, {"project_id": project_id}, dedupe_key=f"{SYNC_JOB}:{project_id}"
        )
    }


def _fetch_commits(repo: str) -> list[dict]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("RICHARD_GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = net.fetch(f"https://api.github.com/repos/{repo}/commits?per_page=50", headers=headers)
    except net.Offline as error:
        raise jobs.Fail(error.message, "offline") from None
    except net.NetError as error:
        raise jobs.Retry(error.message, error.code, error.retry_after) from None
    if response.status in (404, 409):
        raise jobs.Fail(f"{repo} was not found, is private or has no commits.", "not_found")
    if response.status in (403, 429):
        wait = response.headers.get("retry-after", "")
        raise jobs.Retry(
            "GitHub's rate limit is reached.", "rate_limited", int(wait) if wait.isdigit() else None
        )
    if response.status != 200 or not isinstance(response.json, list):
        raise jobs.Retry(f"GitHub answered {response.status}.", "http_error")
    out = []
    for item in response.json:
        if not isinstance(item, dict):
            continue
        commit = item.get("commit") or {}
        author = commit.get("author") or {}
        when = clock.parse(author.get("date") or (commit.get("committer") or {}).get("date"))
        sha, url = str(item.get("sha") or ""), str(item.get("html_url") or "")
        if sha and when and url.startswith("https://github.com/"):
            out.append(
                {
                    "sha": sha[:64],
                    "message": str(commit.get("message") or "").split("\n")[0][:300],
                    "author": str(author.get("name") or "")[:120] or None,
                    "committed_at": clock.iso(when),
                    "url": url[:500],
                }
            )
    return out


def sync(conn: sqlite3.Connection, payload: dict, job) -> dict:
    """Job handler. Commits by every author of the listed public repositories are kept."""
    project_id = payload.get("project_id")
    row = conn.execute("SELECT repos_json FROM projects WHERE id=?", (project_id,)).fetchone()
    if not row:
        raise jobs.Fail("The project no longer exists.", "not_found")
    added, days = 0, {}
    for repo in store.loads(row[0], []):
        for commit in _fetch_commits(repo):
            added += conn.execute(
                "INSERT OR IGNORE INTO project_commits(project_id, repo, sha, message, author, committed_at, "
                "url) VALUES (?,?,?,?,?,?,?)",
                (
                    project_id,
                    repo,
                    commit["sha"],
                    commit["message"],
                    commit["author"],
                    commit["committed_at"],
                    commit["url"],
                ),
            ).rowcount
        for day, number in _commit_days(conn, project_id, repo).items():
            days[(repo, day)] = number
    for (repo, day), number in days.items():
        title = f"{number} commit{'' if number == 1 else 's'} in {repo}"
        key = f"project:{project_id}:commits:{repo}:{day}"
        conn.execute("UPDATE activities SET title=? WHERE auto_key=? AND owner_edited=0", (title, key))
        activities.add(
            conn,
            kind="built",
            title=title,
            day=day,
            project_id=project_id,
            source="project",
            source_ref=f"project:{project_id}",
            auto_key=key,
        )
    latest = conn.execute(
        "SELECT max(committed_at) FROM project_commits WHERE project_id=?", (project_id,)
    ).fetchone()[0]
    if latest:
        conn.execute(
            "UPDATE projects SET last_activity_at=max(COALESCE(last_activity_at,''), ?) WHERE id=?",
            (latest, project_id),
        )
    index(conn, project_id)
    knowledge.recompute(conn)
    return {"added": added}


def _commit_days(conn: sqlite3.Connection, project_id: str, repo: str) -> dict[str, int]:
    days: dict[str, int] = {}
    zone = clock.tz(conn)
    for (stamp,) in conn.execute(
        "SELECT committed_at FROM project_commits WHERE project_id=? AND repo=?", (project_id, repo)
    ):
        day = clock.local_day(clock.parse(stamp), zone)
        if day <= store.today(conn):
            days[day] = days.get(day, 0) + 1
    return days


jobs.register(SYNC_JOB, sync)
