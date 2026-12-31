"""Company and researcher watchlists with timelines (SPEC §2.12)."""

import json
import sqlite3
from datetime import timedelta

from server import clock, search
from server.errors import ApiError, not_found
from server.ids import new_id
from server.intel import views
from server.intel.serialize import ConceptRefs
from server.intel.textutil import slug
from server.intel.urls import safe_canonical


def shape(row: sqlite3.Row) -> dict:
    keys = ("id", "name", "kind", "url", "github_org", "hf_org")
    return {**{k: row[k] for k in keys}, "watched": bool(row["watched"])}


def listing(conn: sqlite3.Connection, *, q=None, watched=None, limit=100, offset=0):
    where, params = [], []
    if q:
        where.append("name LIKE ?")
        params.append(f"%{q}%")
    if watched is not None:
        where.append("watched=?")
        params.append(int(watched))
    rows, total = views.paged(
        conn, "companies", where, params, "watched DESC, name COLLATE NOCASE", limit, offset
    )
    return [shape(r) for r in rows], total


def _check_url(url: str | None) -> str | None:
    if not url:
        return None
    clean = safe_canonical(url, upgrade_http=False)
    if not clean:
        raise ApiError(422, "invalid", "Use a public https link.", fields={"url": "Use a public https link."})
    return clean


def create(conn: sqlite3.Connection, body: dict) -> dict:
    company_id = slug(body["name"])
    if not company_id:
        raise ApiError(422, "invalid", "Use a name with letters or digits.", fields={"name": "Invalid name."})
    if conn.execute("SELECT 1 FROM companies WHERE id=?", (company_id,)).fetchone():
        raise ApiError(409, "conflict", "That company is already listed.")
    conn.execute(
        "INSERT INTO companies(id, name, kind, url, github_org, hf_org, aliases_json, watched) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            company_id,
            body["name"].strip(),
            body["kind"],
            _check_url(body.get("url")),
            body.get("github_org"),
            body.get("hf_org"),
            json.dumps([body["name"].strip()]),
            int(body["watched"]),
        ),
    )
    _index(conn, company_id)
    return shape(conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone())


def update(conn: sqlite3.Connection, company_id: str, patch: dict) -> dict:
    if not conn.execute("SELECT 1 FROM companies WHERE id=?", (company_id,)).fetchone():
        raise not_found("Company")
    if "url" in patch:
        patch["url"] = _check_url(patch["url"])
    if patch.get("watched") is None:
        patch.pop("watched", None)
    else:
        patch["watched"] = int(patch["watched"])
    if patch:
        conn.execute(
            f"UPDATE companies SET {', '.join(k + '=?' for k in patch)} WHERE id=?",
            (*patch.values(), company_id),
        )
    _index(conn, company_id)
    return shape(conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone())


def _index(conn: sqlite3.Connection, company_id: str) -> None:
    row = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
    search.upsert(
        conn,
        "company",
        company_id,
        row["name"],
        row["kind"],
        [],
        None,
        search.route_for("company", company_id),
    )


def _kind(dev_kind: str, subkinds: list[str]) -> str:
    if {"hiring", "researcher_move"} & set(subkinds):
        return "people"
    return {
        "model_release": "model", "paper": "paper", "repo": "github", "inference": "github",
        "product": "product", "pricing": "pricing", "capability": "research", "benchmark": "research",
        "technology": "research",
    }.get(dev_kind, "announcement")  # fmt: skip


def timeline(conn: sqlite3.Connection, company_ids: list[str], limit: int = 60, since: str | None = None):
    """(company id, TimelineEntry) newest first, from developments that mention the company."""
    wanted = set(company_ids)
    if not wanted:
        return []
    since = since or clock.iso(clock.now() - timedelta(days=180))
    out = []
    for row in conn.execute(
        "SELECT id, kind, subkinds_json, title, primary_url, event_at, companies_json FROM developments "
        "WHERE status='active' AND event_at >= ? AND NOT EXISTS (SELECT 1 FROM marks m WHERE "
        "m.entity_type='development' AND m.entity_id=developments.id AND m.hidden=1) ORDER BY event_at DESC",
        (since,),
    ):
        companies = json.loads(row["companies_json"])
        company = next((c for c in companies if c in wanted), None)
        if company:
            out.append(
                (
                    company,
                    {
                        "at": row["event_at"],
                        "kind": _kind(row["kind"], json.loads(row["subkinds_json"])),
                        "title": row["title"],
                        "url": row["primary_url"],
                        "development_id": row["id"],
                    },
                )
            )
        if len(out) >= limit:
            break
    return out


def detail(conn: sqlite3.Connection, company_id: str) -> dict:
    row = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
    if not row:
        raise not_found("Company")
    models, _ = views.model_list(conn, company=company_id, limit=30)
    papers, _ = views.paper_list(conn, company=company_id, limit=20)
    repo_view = views.Repos(conn)
    org = (row["github_org"] or "").lower()
    repos = [
        repo_view.shape(r)
        for r in conn.execute(
            "SELECT * FROM repos WHERE lower(substr(id, 1, ?)) = ? ORDER BY stars DESC NULLS LAST LIMIT 20",
            (len(org) + 1, org + "/"),
        )
    ] if org else []  # fmt: skip
    counts: dict[str, int] = {}
    since = clock.iso(clock.now() - timedelta(days=180))
    for dev in conn.execute(
        "SELECT concepts_json FROM developments WHERE status='active' AND event_at >= ? "
        "AND instr(companies_json, ?) > 0",
        (since, json.dumps(company_id)),
    ):
        for concept in json.loads(dev[0]):
            counts[concept] = counts.get(concept, 0) + 1
    refs = ConceptRefs(conn)
    top = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:8]
    directions = [{"concept": ref, "count": count} for slug_, count in top for ref in refs([slug_])]
    return {
        "company": shape(row),
        "timeline": [entry for _, entry in timeline(conn, [company_id])],
        "models": models,
        "papers": papers,
        "repos": repos,
        "research_directions": directions,
    }


# --- watchlists ------------------------------------------------------------------


def watchlist_shape(row: sqlite3.Row) -> dict:
    defaults = {
        "breaking": True,
        "models": True,
        "papers": False,
        "pricing": True,
        "github": False,
        "people": True,
    }
    return {
        "id": row["id"],
        "name": row["name"],
        "companies": json.loads(row["companies_json"]),
        "topics": json.loads(row["topics_json"]),
        "models": json.loads(row["models_json"]),
        "notify": {**defaults, **json.loads(row["notify_json"])},
    }


def watchlists(conn: sqlite3.Connection) -> list[dict]:
    return [watchlist_shape(r) for r in conn.execute("SELECT * FROM watchlists ORDER BY created_at, id")]


def _check_companies(conn: sqlite3.Connection, ids: list[str]) -> None:
    known = {r[0] for r in conn.execute("SELECT id FROM companies")}
    missing = [i for i in ids if i not in known]
    if missing:
        raise ApiError(
            422, "invalid", "Add the company before putting it on a watchlist.",
            fields={"companies": "Unknown: " + ", ".join(missing[:5])},
        )  # fmt: skip


def save_watchlist(conn: sqlite3.Connection, body: dict, watchlist_id: str | None = None) -> dict:
    now = clock.now_iso()
    if "companies" in body:
        _check_companies(conn, body["companies"])
    columns = {
        "name": body.get("name"),
        "companies_json": json.dumps(body["companies"]) if "companies" in body else None,
        "topics_json": json.dumps(body["topics"]) if "topics" in body else None,
        "models_json": json.dumps(body["models"]) if "models" in body else None,
        "notify_json": json.dumps(body["notify"]) if "notify" in body else None,
    }
    columns = {k: v for k, v in columns.items() if v is not None}
    if watchlist_id is None:
        watchlist_id = new_id("wl")
        conn.execute(
            f"INSERT INTO watchlists(id, created_at, updated_at, {', '.join(columns)}) "
            f"VALUES (?,?,?,{','.join('?' * len(columns))})",
            (watchlist_id, now, now, *columns.values()),
        )
    else:
        if not conn.execute("SELECT 1 FROM watchlists WHERE id=?", (watchlist_id,)).fetchone():
            raise not_found("Watchlist")
        if columns:
            conn.execute(
                f"UPDATE watchlists SET {', '.join(k + '=?' for k in columns)}, updated_at=? WHERE id=?",
                (*columns.values(), now, watchlist_id),
            )
    row = conn.execute("SELECT * FROM watchlists WHERE id=?", (watchlist_id,)).fetchone()
    search.upsert(
        conn,
        "watchlist",
        watchlist_id,
        row["name"],
        None,
        [],
        None,
        search.route_for("watchlist", watchlist_id),
    )
    return watchlist_shape(row)


def delete_watchlist(conn: sqlite3.Connection, watchlist_id: str) -> None:
    if not conn.execute("DELETE FROM watchlists WHERE id=?", (watchlist_id,)).rowcount:
        raise not_found("Watchlist")
    search.delete(conn, "watchlist", watchlist_id)
