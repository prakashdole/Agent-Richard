"""Background job handlers and the once-a-minute scheduler."""

import importlib
import logging
import sqlite3
from datetime import timedelta

from server import clock, config, db, jobs, settings_store
from server.intel import bootstrap, developments, pipeline, registry
from server.intel.adapters import SourceError
from server.providers import x_billing

logger = logging.getLogger(__name__)
# A manual "refresh everything" does not re-ask a source tried this recently.
MIN_GAP = timedelta(minutes=5)


def refresh_source_job(conn: sqlite3.Connection, payload: dict, job: jobs.Job) -> dict:
    try:
        return pipeline.refresh_source(conn, payload["source_id"])
    except SourceError as error:
        if error.retryable:
            raise jobs.Retry(error.message, code=error.code, retry_after=error.retry_after) from None
        raise jobs.Fail(error.message, code=error.code) from None


def fetchable(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Enabled sources that have an adapter and whatever credentials they need."""
    rows = conn.execute("SELECT * FROM sources WHERE enabled=1 ORDER BY id").fetchall()
    return [
        r
        for r in rows
        if r["adapter"] in registry.FETCHERS
        and registry.configured(dict(r))
        and not (r["adapter"] == "x" and x_billing.blocker(conn))
    ]


def refresh_all_job(conn: sqlite3.Connection, payload: dict, job: jobs.Job) -> dict:
    """Run every source in turn. One failing source never stops the others."""
    cutoff = clock.iso(clock.now() - MIN_GAP)
    due = [r for r in fetchable(conn) if not r["last_attempt_at"] or r["last_attempt_at"] <= cutoff]
    done, failed = [], {}
    for number, source in enumerate(due, 1):
        if job.cancelled():
            break
        job.progress(f"{number}/{len(due)} {source['name']}")
        try:
            pipeline.refresh_source(conn, source["id"])
            done.append(source["id"])
        except SourceError as error:
            failed[source["id"]] = error.code
    return {"refreshed": done, "failed": failed}


def rescore_job(conn: sqlite3.Connection, payload: dict, job: jobs.Job) -> dict:
    count = developments.rescore(conn)
    bootstrap.set_state(conn, "last_rescore_at", clock.now_iso())
    return {"rescored": count}


def register_handlers() -> None:
    jobs.register("refresh_source", refresh_source_job)
    jobs.register("refresh_all", refresh_all_job)
    jobs.register("rescore", rescore_job)
    try:
        importlib.import_module("server.personal.jobs")
    except ModuleNotFoundError as error:
        if error.name != "server.personal.jobs":
            raise


def schedule(conn: sqlite3.Connection) -> int:
    """Enqueue due sources. One timestamp per source means a long sleep causes one catch-up, not many."""
    if config.load().offline or not settings_store.value(conn, "background_updates"):
        return 0
    now = clock.now_iso()
    due = [r for r in fetchable(conn) if not r["next_attempt_at"] or r["next_attempt_at"] <= now]
    for source in due:
        jobs.enqueue(conn, "refresh_source", {"source_id": source["id"]}, dedupe_key=f"source:{source['id']}")
    last = clock.parse(bootstrap.state(conn, "last_rescore_at"))
    if not last or clock.now() - last >= timedelta(hours=6):
        jobs.enqueue(conn, "rescore", dedupe_key="rescore")
    conn.execute("DELETE FROM jobs WHERE state IN ('succeeded','failed','cancelled') AND updated_at < ?",
                 (clock.iso(clock.now() - timedelta(days=14)),))  # fmt: skip
    return len(due)


def tick() -> None:
    conn = db.connect("owner")
    try:
        schedule(conn)
        conn.commit()
    finally:
        conn.close()
