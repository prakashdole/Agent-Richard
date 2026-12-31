"""Durable jobs: queued → running → succeeded | retryable | failed | cancelled.

register(kind, handler) then enqueue(conn, kind, payload, dedupe_key=...). One runner
thread leases jobs atomically. A handler receives (conn, payload, job) and returns a
JSON-able result; it raises Retry for transient trouble (at most two retries).
"""

import json
import logging
import random
import sqlite3
import threading
from collections.abc import Callable
from datetime import timedelta

from server import clock, db
from server.errors import ApiError
from server.ids import new_id

logger = logging.getLogger(__name__)
ACTIVE = ("queued", "running", "retryable")
LEASE_SECONDS = 600
MAX_ATTEMPTS = 3  # the first try plus two retries
Handler = Callable[[sqlite3.Connection, dict, "Job"], dict | None]
_handlers: dict[str, Handler] = {}
_wake = threading.Event()


class Retry(Exception):
    """A transient failure. retry_after honours a provider's Retry-After hint (seconds)."""

    def __init__(self, message: str, code: str = "network", retry_after: int | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.retry_after = retry_after


class Fail(Exception):
    """A permanent failure with a safe message."""

    def __init__(self, message: str, code: str = "failed"):
        super().__init__(message)
        self.message = message
        self.code = code


class Job:
    def __init__(self, conn: sqlite3.Connection, row: sqlite3.Row):
        self.id: str = row["id"]
        self.kind: str = row["kind"]
        self.attempts: int = row["attempts"]
        self.payload: dict = json.loads(row["payload_json"] or "{}")
        self._conn = conn

    def cancelled(self) -> bool:
        row = self._conn.execute("SELECT state FROM jobs WHERE id=?", (self.id,)).fetchone()
        return not row or row[0] == "cancelled"

    def progress(self, text: str) -> None:
        """Record a short progress note. Commits, so call it before writing data."""
        self._conn.execute(
            "UPDATE jobs SET progress=?, updated_at=? WHERE id=?", (text[:200], clock.now_iso(), self.id)
        )
        self._conn.commit()


def register(kind: str, handler: Handler) -> None:
    _handlers[kind] = handler


def enqueue(
    conn: sqlite3.Connection,
    kind: str,
    payload: dict | None = None,
    *,
    dedupe_key: str | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    delay_seconds: float = 0,
) -> str:
    """Add a job, or return the id of the active job with the same dedupe_key. Does not commit."""
    if dedupe_key:
        row = conn.execute(
            f"SELECT id FROM jobs WHERE dedupe_key=? AND state IN ({','.join('?' * len(ACTIVE))})",
            (dedupe_key, *ACTIVE),
        ).fetchone()
        if row:
            return row[0]
    job_id = new_id("job")
    stamp = clock.now()
    conn.execute(
        "INSERT INTO jobs(id, kind, dedupe_key, state, attempts, max_attempts, run_after, payload_json, "
        "created_at, updated_at) VALUES (?,?,?,'queued',0,?,?,?,?,?)",
        (
            job_id,
            kind,
            dedupe_key,
            max_attempts,
            clock.iso(stamp + timedelta(seconds=delay_seconds)),
            json.dumps(payload or {}),
            clock.iso(stamp),
            clock.iso(stamp),
        ),
    )
    _wake.set()
    return job_id


def shape(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "state": row["state"],
        "attempts": row["attempts"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "error": {"code": row["error_code"], "message": row["error_message"] or ""}
        if row["error_code"]
        else None,
        "progress": row["progress"],
    }


def get(conn: sqlite3.Connection, job_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return shape(row) if row else None


def cancel(conn: sqlite3.Connection, job_id: str) -> dict:
    row = conn.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "Job not found.")
    if row[0] not in ACTIVE:
        raise ApiError(409, "conflict", "This job has already finished.")
    conn.execute(
        "UPDATE jobs SET state='cancelled', lease_until=NULL, updated_at=? WHERE id=?",
        (clock.now_iso(), job_id),
    )
    return get(conn, job_id)


def _lease(conn: sqlite3.Connection) -> sqlite3.Row | None:
    now = clock.now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        # A runner that died mid-job leaves an expired lease: give the job another try or fail it.
        conn.execute(
            "UPDATE jobs SET state=CASE WHEN attempts < max_attempts THEN 'retryable' ELSE 'failed' END, "
            "error_code='interrupted', error_message='Richard stopped while this job was running.', "
            "lease_until=NULL, updated_at=? WHERE state='running' AND lease_until < ?",
            (clock.iso(now), clock.iso(now)),
        )
        row = conn.execute(
            "SELECT id FROM jobs WHERE state IN ('queued','retryable') AND (run_after IS NULL OR run_after<=?) "
            "ORDER BY run_after, id LIMIT 1",
            (clock.iso(now),),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE jobs SET state='running', attempts=attempts+1, lease_until=?, progress=NULL, "
                "updated_at=? WHERE id=?",
                (clock.iso(now + timedelta(seconds=LEASE_SECONDS)), clock.iso(now), row[0]),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (row[0],)).fetchone()
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
    return row


def _finish(conn: sqlite3.Connection, job: Job, state: str, **fields) -> None:
    columns = {"state": state, "lease_until": None, "updated_at": clock.now_iso(), **fields}
    conn.execute(
        f"UPDATE jobs SET {', '.join(name + '=?' for name in columns)} WHERE id=? AND state='running'",
        (*columns.values(), job.id),
    )
    conn.commit()


def retry_delay(attempts: int, hint: int | None) -> float:
    base = 30 * (4 ** max(0, attempts - 1))
    delay = base + random.uniform(0, base / 4)
    return min(max(delay, hint or 0), 6 * 3600)


def run_next(workspace: str = "owner") -> bool:
    """Lease and run one due job. Returns False when nothing is due."""
    conn = db.connect(workspace)
    try:
        row = _lease(conn)
        if not row:
            return False
        job = Job(conn, row)
        handler = _handlers.get(job.kind)
        try:
            if handler is None:
                raise Fail("Richard does not know how to run this job.", code="unknown_kind")
            result = handler(conn, job.payload, job)
            if job.cancelled():
                conn.rollback()
                return True
            _finish(
                conn,
                job,
                "succeeded",
                result_json=json.dumps(result or {}),
                error_code=None,
                error_message=None,
            )
        except Retry as error:
            conn.rollback()
            if job.attempts >= row["max_attempts"]:
                _finish(conn, job, "failed", error_code=error.code, error_message=error.message)
            else:
                run_after = clock.iso(
                    clock.now() + timedelta(seconds=retry_delay(job.attempts, error.retry_after))
                )
                _finish(
                    conn,
                    job,
                    "retryable",
                    run_after=run_after,
                    error_code=error.code,
                    error_message=error.message,
                )
        except (Fail, ApiError) as error:
            conn.rollback()
            _finish(conn, job, "failed", error_code=error.code, error_message=error.message)
        except Exception as error:  # noqa: BLE001 — log the class only so private data stays out of logs
            conn.rollback()
            logger.error("Job %s (%s) failed: %s", job.id, job.kind, type(error).__name__)
            _finish(
                conn,
                job,
                "failed",
                error_code="internal",
                error_message=f"The job failed ({type(error).__name__}).",
            )
        return True
    finally:
        conn.close()


def run_pending(workspace: str = "owner", limit: int = 100) -> int:
    count = 0
    while count < limit and run_next(workspace):
        count += 1
    return count


class Runner(threading.Thread):
    """Runs due jobs; calls `tick` (the scheduler) about once a minute when given."""

    def __init__(self, tick: Callable[[], None] | None = None, interval: float = 2.0):
        super().__init__(name="richard-runner", daemon=True)
        self.tick = tick
        self.interval = interval
        self.stopping = threading.Event()

    def run(self) -> None:
        last_tick = None
        while not self.stopping.is_set():
            try:
                now = clock.now()
                # Wall-clock comparison: after sleep this fires once, never in a burst.
                if self.tick and (last_tick is None or abs((now - last_tick).total_seconds()) >= 60):
                    last_tick = now
                    self.tick()
                for workspace in db.WORKSPACES:
                    if workspace == "owner" or db.path_for(workspace).exists():
                        while not self.stopping.is_set() and run_next(workspace):
                            pass
            except Exception as error:  # noqa: BLE001
                logger.error("Runner: %s", type(error).__name__)
            _wake.wait(self.interval)
            _wake.clear()

    def stop(self) -> None:
        self.stopping.set()
        _wake.set()
        if self.is_alive():
            self.join(5)
