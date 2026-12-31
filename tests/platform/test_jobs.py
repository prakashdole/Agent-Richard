"""Durable job states, retries, dedupe, cancellation and crash recovery."""

from server import clock, jobs


def _state(conn, job_id):
    return jobs.get(conn, job_id)


def test_success_and_dedupe(conn):
    seen = []
    jobs.register("t_ok", lambda c, payload, job: seen.append(payload) or {"done": 1})
    first = jobs.enqueue(conn, "t_ok", {"n": 1}, dedupe_key="k")
    assert jobs.enqueue(conn, "t_ok", {"n": 2}, dedupe_key="k") == first
    conn.commit()
    assert jobs.run_pending() == 1
    assert seen == [{"n": 1}]
    assert _state(conn, first)["state"] == "succeeded"
    assert jobs.enqueue(conn, "t_ok", {"n": 3}, dedupe_key="k") != first


def test_two_retries_then_failed(conn, monkeypatch):
    calls = []

    def flaky(c, payload, job):
        calls.append(job.attempts)
        c.execute("INSERT INTO app_state(key, value) VALUES ('partial', '1')")
        raise jobs.Retry("The source is busy.", code="rate_limited", retry_after=900)

    jobs.register("t_flaky", flaky)
    job_id = jobs.enqueue(conn, "t_flaky")
    conn.commit()
    jobs.run_pending()
    job = _state(conn, job_id)
    assert job["state"] == "retryable" and job["error"]["code"] == "rate_limited"
    run_after = conn.execute("SELECT run_after FROM jobs WHERE id=?", (job_id,)).fetchone()[0]
    assert (clock.parse(run_after) - clock.now()).total_seconds() >= 900
    assert jobs.run_pending() == 0  # not due yet
    for hours in (1, 3):
        monkeypatch.setenv("RICHARD_FAKE_NOW", f"2026-12-31T{6 + hours:02d}:30:00Z")
        jobs.run_pending()
    assert calls == [1, 2, 3]
    assert _state(conn, job_id)["state"] == "failed"
    assert not conn.execute("SELECT 1 FROM app_state WHERE key='partial'").fetchone()


def test_permanent_and_unexpected_errors(conn):
    def bad(c, payload, job):
        raise ValueError("conversation text must not leak")

    jobs.register("t_bad", bad)
    job_id = jobs.enqueue(conn, "t_bad")
    unknown = jobs.enqueue(conn, "nobody_handles_this")
    conn.commit()
    jobs.run_pending()
    error = _state(conn, job_id)["error"]
    assert error["code"] == "internal" and "leak" not in error["message"]
    assert _state(conn, unknown)["error"]["code"] == "unknown_kind"


def test_cancel(client, conn):
    jobs.register("t_ok", lambda c, p, j: {})
    job_id = jobs.enqueue(conn, "t_ok")
    conn.commit()
    response = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert response.status_code == 200 and response.json()["state"] == "cancelled"
    assert jobs.run_pending() == 0
    assert client.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 409
    assert client.get("/api/v1/jobs/job_missing").status_code == 404


def test_expired_lease_is_recovered(conn):
    jobs.register("t_ok", lambda c, p, j: {})
    job_id = jobs.enqueue(conn, "t_ok")
    conn.execute(
        "UPDATE jobs SET state='running', attempts=1, lease_until='2026-12-31T00:00:00Z' WHERE id=?",
        (job_id,),
    )
    conn.commit()
    assert jobs.run_pending() == 1
    job = _state(conn, job_id)
    assert job["state"] == "succeeded" and job["attempts"] == 2
