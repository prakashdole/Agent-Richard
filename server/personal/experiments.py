"""Personal experiments: GPU and inference runs, their cost, bests and comparisons."""

from __future__ import annotations

import sqlite3

from server import clock, search
from server.errors import ApiError
from server.ids import new_id
from server.personal import activities, knowledge, store
from server.personal.experiments_math import concepts_of, cost_formula, cost_per_million

COLUMNS = (
    "title",
    "project_id",
    "run_at",
    "status",
    "failure_reason",
    "model_name",
    "model_version",
    "gpu",
    "gpu_count",
    "gpu_memory_gb",
    "engine",
    "engine_version",
    "quantisation",
    "context_length",
    "concurrency",
    "prefill_tps",
    "decode_tps",
    "aggregate_tps",
    "ttft_ms",
    "memory_used_gb",
    "spec_decoding",
    "hourly_cost_usd",
    "config_text",
    "results_text",
    "notes",
)
# name, unit, higher is better
METRICS = (
    ("aggregate_tps", "tokens/s", True),
    ("prefill_tps", "tokens/s", True),
    ("decode_tps", "tokens/s", True),
    ("ttft_ms", "ms", False),
    ("cost_per_million_tokens", "USD per 1M tokens", False),
)
COMPARED = (
    "model_name",
    "model_version",
    "gpu",
    "gpu_count",
    "gpu_memory_gb",
    "engine",
    "engine_version",
    "quantisation",
    "context_length",
    "concurrency",
    "spec_method",
    "spec_draft_model",
    "spec_tokens",
    "hourly_cost_usd",
)


def _run(row: sqlite3.Row) -> dict:
    run = dict(row)
    run["spec_decoding"] = store.loads(run.pop("spec_decoding_json", None), None)
    run["cost_per_million_tokens"] = cost_per_million(run["hourly_cost_usd"], run["aggregate_tps"])
    spec = run["spec_decoding"] or {}
    run["spec_method"] = spec.get("method")
    run["spec_draft_model"] = spec.get("draft_model")
    run["spec_tokens"] = spec.get("num_speculative_tokens")
    return run


def all_runs(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM experiments ORDER BY COALESCE(run_at, created_at), created_at, rowid")
    return [_run(r) for r in rows]


def group_key(run: dict) -> tuple[str, str, str] | None:
    """Runs are comparable when model, GPU and engine are all recorded and equal."""
    values = [str(run.get(k) or "").strip() for k in ("model_name", "gpu", "engine")]
    return tuple(v.lower() for v in values) if all(values) else None


def bests(runs: list[dict]) -> list[dict]:
    """The best successful run per metric within each model, GPU and engine group."""
    groups: dict[tuple, list[dict]] = {}
    for run in runs:
        key = group_key(run)
        if key and run["status"] == "success":
            groups.setdefault(key, []).append(run)
    out = []
    for members in groups.values():
        for metric, unit, higher in METRICS:
            valued = [r for r in members if r[metric] is not None]
            if not valued:
                continue
            winner = (max if higher else min)(valued, key=lambda r: r[metric])
            out.append(
                {
                    "metric": metric,
                    "unit": unit,
                    "higher_is_better": higher,
                    "group": {k: winner[k] for k in ("model_name", "gpu", "engine")},
                    "value": winner[metric],
                    "runs": len(valued),
                    "run": winner,
                }
            )
    return out


def _held(runs: list[dict]) -> dict[str, list[str]]:
    """Which metrics each run holds a best for. One run alone is not a "best"."""
    held: dict[str, list[str]] = {}
    for best in bests(runs):
        if best["runs"] >= 2:
            held.setdefault(best["run"]["id"], []).append(best["metric"])
    return held


def summary(run: dict, held: dict[str, list[str]]) -> dict:
    keys = (
        "id",
        "title",
        "run_at",
        "status",
        "model_name",
        "gpu",
        "engine",
        "aggregate_tps",
        "ttft_ms",
        "cost_per_million_tokens",
    )
    return {**{k: run[k] for k in keys}, "personal_bests": held.get(run["id"], [])}


def previous_run(run: dict, runs: list[dict]) -> dict | None:
    """The comparable run just before this one (`runs` is in time order)."""
    key = group_key(run)
    if not key:
        return None
    position = next(i for i, r in enumerate(runs) if r["id"] == run["id"])
    return next(
        (r for r in reversed(runs[:position]) if group_key(r) == key and r["status"] != "failed"), None
    )


def detail(conn: sqlite3.Connection, experiment_id: str) -> dict:
    runs = all_runs(conn)
    run = next((r for r in runs if r["id"] == experiment_id), None)
    if not run:
        raise ApiError(404, "not_found", "No such experiment.")
    held = _held(runs)
    earlier = previous_run(run, runs)
    out = {k: run.get(k) for k in COLUMNS if k != "project_id"}
    out.update(summary(run, held))
    out.update(
        project=store.project_ref(conn, run["project_id"]),
        cost_formula=cost_formula(run["hourly_cost_usd"], run["aggregate_tps"]),
        previous=summary(earlier, held) if earlier else None,
    )
    return out


def listing(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    status: str | None = None,
    model: str | None = None,
    project: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    runs = all_runs(conn)
    held = _held(runs)
    low, high = store.utc_range(conn, start, end)
    picked = []
    for run in reversed(runs):
        at = run["run_at"] or run["created_at"]
        text = " ".join(str(run.get(k) or "") for k in ("title", "model_name", "gpu", "engine", "notes"))
        if (
            (status and run["status"] != status)
            or (model and run["model_name"] != model)
            or (project and run["project_id"] != project)
            or (q and q.lower() not in text.lower())
            or (low and at < low)
            or (high and at >= high)
        ):
            continue
        picked.append(run)
    return [summary(r, held) for r in picked[offset : offset + limit]], len(picked)


def best_list(conn: sqlite3.Connection) -> list[dict]:
    runs = all_runs(conn)
    held = _held(runs)
    return [
        {**{k: v for k, v in b.items() if k != "run"}, "experiment": summary(b["run"], held)}
        for b in bests(runs)
    ]


def compare_runs(picked: list[dict], held: dict) -> dict:
    """Metrics side by side, the fields that differ, and why the numbers may not compare."""
    metrics = []
    for name, unit, higher in METRICS:
        values = [r[name] for r in picked]
        usable = [(v, i) for i, v in enumerate(values) if v is not None and picked[i]["status"] != "failed"]
        best = None
        if len(usable) >= 2:
            best = (max if higher else min)(usable, key=lambda p: p[0])[1]
        metrics.append(
            {"name": name, "unit": unit, "higher_is_better": higher, "values": values, "best_index": best}
        )
    differences, warnings = [], []
    for field in COMPARED:
        values = [r.get(field) for r in picked]
        normal = {str(v).strip().lower() if isinstance(v, str) else v for v in values}
        if len(normal) > 1:
            differences.append({"field": field, "values": values})
    keys = [group_key(r) for r in picked]
    comparable = all(keys) and len(set(keys)) == 1
    if not all(keys):
        warnings.append("Model, GPU or engine is not recorded for every run, so they may not be comparable.")
    elif not comparable:
        warnings.append("The runs differ in model, GPU or engine, so the numbers are not like for like.")
    changed = {d["field"] for d in differences}
    for field, meaning in (
        ("concurrency", "Concurrency differs: throughput and latency depend on it."),
        ("context_length", "Context length differs: it changes memory use and prefill time."),
        ("gpu_count", "GPU count differs: compare per-GPU numbers before drawing conclusions."),
        ("quantisation", "Quantisation differs: speed gains may come with different output quality."),
        ("engine_version", "Engine versions differ."),
    ):
        if field in changed:
            warnings.append(meaning)
    if any(r["status"] != "success" for r in picked):
        warnings.append("A failed or partial run is included.")
    return {
        "experiments": [summary(r, held) for r in picked],
        "metrics": metrics,
        "differences": differences,
        "comparable": comparable,
        "warnings": warnings,
    }


def compare(conn: sqlite3.Connection, ids: str) -> dict:
    wanted = list(dict.fromkeys(i for i in ids.split(",") if i))
    if not 2 <= len(wanted) <= 6:
        raise ApiError(422, "invalid", "Choose 2 to 6 experiments to compare.", fields={"ids": "2 to 6."})
    runs = all_runs(conn)
    by_id = {r["id"]: r for r in runs}
    if any(i not in by_id for i in wanted):
        raise ApiError(404, "not_found", "One of those experiments no longer exists.")
    return compare_runs([by_id[i] for i in wanted], _held(runs))


# --- changes -----------------------------------------------------------------------------


def _check(conn: sqlite3.Connection, data: dict) -> None:
    if data.get("status") == "failed" and not (data.get("failure_reason") or "").strip():
        raise ApiError(422, "invalid", "Say why the run failed.", fields={"failure_reason": "Required."})
    if data.get("run_at"):
        moment = clock.parse(data["run_at"])
        if not moment:
            raise ApiError(
                422, "invalid", "Use a date or time like 2026-12-31.", fields={"run_at": "Invalid."}
            )
        if clock.local_day(moment, clock.tz(conn)) > store.today(conn):
            raise ApiError(422, "invalid", "A run cannot be in the future.", fields={"run_at": "Future."})
    if data.get("project_id") and not store.project_ref(conn, data["project_id"]):
        raise ApiError(422, "invalid", "That project does not exist.", fields={"project_id": "Not found."})


def _columns(data: dict) -> dict:
    out = {}
    for key, value in data.items():
        if key == "spec_decoding":
            out["spec_decoding_json"] = store.dumps(value) if value else None
        elif key == "run_at" and value:
            day_only = len(value) == 10
            out[key] = f"{value}T06:30:00Z" if day_only else clock.iso(clock.parse(value))
        else:
            out[key] = value
    return out


def index(conn: sqlite3.Connection, experiment_id: str) -> None:
    row = conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    body = "\n".join(str(row[k] or "") for k in ("results_text", "notes", "failure_reason", "config_text"))
    search.upsert(
        conn,
        "experiment",
        experiment_id,
        row["title"],
        body,
        [str(row[k] or "") for k in ("model_name", "gpu", "engine", "quantisation")],
        store.day_of(conn, row["run_at"] or row["created_at"]),
        search.route_for("experiment", experiment_id),
    )


def _activity(conn: sqlite3.Connection, experiment_id: str) -> None:
    run = _run(conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone())
    failed = run["status"] == "failed"
    title = f"{'Failed run' if failed else 'Ran'}: {run['title']}"
    day = store.day_of(conn, run["run_at"] or run["created_at"])
    ref, concepts = f"experiment:{experiment_id}", concepts_of(run)
    row = conn.execute("SELECT id, owner_edited FROM activities WHERE auto_key=?", (ref,)).fetchone()
    if not row:
        activities.add(
            conn,
            kind="experimented",
            title=title,
            day=day,
            details=run["failure_reason"] if failed else None,
            project_id=run["project_id"],
            concepts=concepts,
            source="experiment",
            source_ref=ref,
            auto_key=ref,
        )
    elif not row["owner_edited"]:
        conn.execute(
            "UPDATE activities SET title=?, day=?, details=?, project_id=?, concepts_json=?, updated_at=? "
            "WHERE id=?",
            (
                title[:200],
                day,
                run["failure_reason"] if failed else None,
                run["project_id"],
                store.dumps(concepts),
                clock.now_iso(),
                row["id"],
            ),
        )
        activities.index(conn, row["id"])


def create(conn: sqlite3.Connection, body: dict) -> dict:
    _check(conn, body)
    experiment_id, stamp = new_id("exp"), clock.now_iso()
    columns = _columns({k: body[k] for k in COLUMNS if k in body})
    columns.setdefault("status", "success")
    columns["run_at"] = columns.get("run_at") or stamp
    names = ["id", "created_at", "updated_at", *columns]
    conn.execute(
        f"INSERT INTO experiments({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
        (experiment_id, stamp, stamp, *columns.values()),
    )
    index(conn, experiment_id)
    _activity(conn, experiment_id)
    activities.touch_project(conn, body.get("project_id"), store.day_of(conn, columns["run_at"]))
    knowledge.recompute(conn)
    return detail(conn, experiment_id)


def update(conn: sqlite3.Connection, experiment_id: str, patch: dict) -> dict:
    row = conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "No such experiment.")
    patch = {k: v for k, v in patch.items() if not (k in ("title", "status") and v is None)}
    _check(conn, {**dict(row), **patch, "run_at": patch.get("run_at"), "project_id": patch.get("project_id")})
    columns = _columns(patch)
    if columns:
        sets = ", ".join(f"{name}=?" for name in columns)
        conn.execute(
            f"UPDATE experiments SET {sets}, updated_at=? WHERE id=?",
            (*columns.values(), clock.now_iso(), experiment_id),
        )
        index(conn, experiment_id)
        _activity(conn, experiment_id)
        activities.touch_project(conn, patch.get("project_id"))
        knowledge.recompute(conn)
    return detail(conn, experiment_id)


def delete_rows(conn: sqlite3.Connection, experiment_id: str) -> dict[str, int]:
    search.delete(conn, "experiment", experiment_id)
    return {
        "activities": activities.remove(conn, "source_ref=?", (f"experiment:{experiment_id}",)),
        "evidence": conn.execute(
            "DELETE FROM evidence WHERE source_type='experiment' AND source_id=?", (experiment_id,)
        ).rowcount,
        "experiments": conn.execute("DELETE FROM experiments WHERE id=?", (experiment_id,)).rowcount,
    }


def delete(conn: sqlite3.Connection, experiment_id: str) -> dict:
    if not conn.execute("SELECT 1 FROM experiments WHERE id=?", (experiment_id,)).fetchone():
        raise ApiError(404, "not_found", "No such experiment.")
    affected = delete_rows(conn, experiment_id)
    knowledge.recompute(conn)
    return {"deleted": True, "affected": affected}
