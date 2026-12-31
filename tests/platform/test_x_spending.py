"""X reads cost money: nothing is sent without a price and a cap, and every call is on the ledger."""

import json
from datetime import timedelta

import httpx
import pytest

from server import clock, db, jobs, net, usage
from server.intel import pipeline, tasks, x_accounts
from server.intel.adapters import SourceError
from server.providers import x_billing

TOKEN = "test-token-not-real"


@pytest.fixture
def ready(conn, monkeypatch):
    for name, value in {
        "RICHARD_X_BEARER_TOKEN": TOKEN,
        "RICHARD_X_USD_PER_POST_READ": "0.005",
        "RICHARD_X_RATES_CHECKED_ON": "2026-12-31",
        "RICHARD_X_MONTHLY_CAP_USD": "1",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("RICHARD_OFFLINE", "0")
    conn.execute("UPDATE sources SET enabled=1 WHERE id='x'")
    conn.commit()
    return monkeypatch


def post_id(days_ago: float = 0, sequence: int = 0) -> str:
    """A real-shaped post id: milliseconds since the X epoch in the high bits."""
    moment = clock.now() - timedelta(days=days_ago)
    return str(((int(moment.timestamp() * 1000) - 1288834974657) << 22) + sequence)


def answer(posts: int, days_ago: float = 0):
    calls = []

    def handler(request):
        calls.append(request)
        number = len(calls)
        data = [
            {
                "id": post_id(days_ago, number * 100 + n),
                "text": f"vLLM note {number}.{n}",
                "created_at": "2026-12-31T05:00:00.000Z",
            }
            for n in range(posts)
        ]
        meta = {"result_count": posts, **({"newest_id": data[-1]["id"]} if data else {})}
        return httpx.Response(200, json={"data": data, "meta": meta} if data else {"meta": meta})

    return calls, handler


def mock(monkeypatch, handler):
    monkeypatch.setattr(net, "_transport", httpx.MockTransport(handler))


def ledger(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM usage_ledger ORDER BY rowid")]


def source(client, header=None):
    rows = client.get("/api/v1/sources", headers=header or {}).json()["items"]
    return next(s for s in rows if s["id"] == "x")


def test_the_watch_list_becomes_two_queries_naming_every_handle_once():
    queries = x_accounts.default_queries()
    assert len(queries) == 3 and queries[0] == x_accounts.TOPIC_QUERY
    assert [len(q) for q in queries[1:]] == [327, 306] and all(len(q) <= 480 for q in queries)
    named = [w.removeprefix("from:") for q in queries[1:] for w in q.strip("()").split() if "from:" in w]
    named = [n.strip("()") for n in named]
    assert len(x_accounts.HANDLES) == 33 and sorted(named) == sorted(x_accounts.HANDLES)
    assert all(q.endswith(") -is:retweet") for q in queries[1:])
    long_list = x_accounts.account_queries(["a" * 15] * 60)
    assert len(long_list) == 4 and all(len(q) <= 480 for q in long_list)


@pytest.mark.parametrize(
    ("name", "value", "reason"),
    [
        ("RICHARD_X_BEARER_TOKEN", "", "RICHARD_X_BEARER_TOKEN"),
        ("RICHARD_X_USD_PER_POST_READ", "", "price"),
        ("RICHARD_X_USD_PER_POST_READ", "free", "price"),
        ("RICHARD_X_RATES_CHECKED_ON", "", "31 days"),
        ("RICHARD_X_RATES_CHECKED_ON", "2026-11-29", "31 days"),
        ("RICHARD_X_MONTHLY_CAP_USD", "", "cap above 0"),
        ("RICHARD_X_MONTHLY_CAP_USD", "0", "cap above 0"),
    ],
)
def test_nothing_is_sent_until_price_date_and_cap_are_set(client, conn, ready, name, value, reason):
    ready.setenv(name, value)
    calls, handler = answer(1)
    mock(ready, handler)
    row = source(client)
    assert row["state"] == "not_configured" and reason in row["reason"] and not row["configured"]
    assert row["last_error"] == {"code": "not_configured", "message": row["reason"]}
    refused = client.post("/api/v1/sources/x/refresh")
    assert refused.status_code == 409 and reason in refused.json()["message"]
    with pytest.raises(SourceError):
        pipeline.refresh_source(conn, "x")
    tasks.schedule(conn)
    assert not conn.execute("SELECT 1 FROM jobs WHERE payload_json LIKE '%\"x\"%'").fetchone()
    assert calls == [] and ledger(conn) == []


def test_a_price_checked_31_days_ago_is_still_current(client, ready):
    ready.setenv("RICHARD_X_RATES_CHECKED_ON", "2026-11-30")
    assert source(client)["state"] == "never_run"


def test_a_cap_below_the_worst_case_blocks_before_any_call(client, conn, ready):
    ready.setenv("RICHARD_X_MONTHLY_CAP_USD", "0.10")  # 3 queries × 10 posts × $0.005 = $0.15
    calls, handler = answer(1)
    mock(ready, handler)
    row = source(client)
    assert row["state"] == "blocked" and row["configured"] and "$0.150" in row["reason"]
    refused = client.post("/api/v1/sources/x/refresh")
    assert refused.status_code == 409 and refused.json()["code"] == "budget"
    with pytest.raises(SourceError) as error:
        pipeline.refresh_source(conn, "x")
    assert error.value.code == "budget" and calls == [] and ledger(conn) == []
    assert conn.execute("SELECT failures FROM sources WHERE id='x'").fetchone()[0] == 0
    assert client.get("/api/v1/home").json()["sources"]["blocked"] == 1


def test_each_call_is_reserved_at_the_maximum_and_settled_at_the_posts_returned(client, conn, ready):
    reserved = []
    calls, handler = answer(4)

    def spy(request):
        with db.connect("owner") as other:
            reserved.append([r[0] for r in other.execute("SELECT reserved_usd FROM usage_ledger")])
        return handler(request)

    mock(ready, spy)
    pipeline.refresh_source(conn, "x")
    assert reserved[0] == [0.05, 0.05, 0.05]  # the whole refresh is held before the first call
    rows = ledger(conn)
    assert [(r["provider"], r["task"], r["posts_read"], r["actual_usd"]) for r in rows] == [
        ("x", "source refresh", 4, 0.02)
    ] * 3
    assert [r.url.params["max_results"] for r in calls] == ["10"] * 3
    assert [r.url.params["query"] for r in calls] == x_accounts.default_queries()
    assert all(r.headers["authorization"] == f"Bearer {TOKEN}" for r in calls)
    report = client.get("/api/v1/usage")
    body = report.json()
    assert body["providers"]["x"] == {
        "spent_usd": 0.06, "monthly_cap_usd": 1.0, "remaining_usd": 0.94, "unknown_charges": 0
    }  # fmt: skip
    assert body["providers"]["fireworks"]["spent_usd"] == 0 and body["spent_usd"] == 0.06
    assert body["entries"][0]["posts_read"] == 4
    settings = client.get("/api/v1/settings")
    assert settings.json()["providers"]["x"]["max_usd_per_refresh"] == 0.15
    assert settings.json()["providers"]["x"]["spent_this_month_usd"] == 0.06
    assert settings.json()["providers"]["fireworks"]["spent_this_month_usd"] == 0
    assert TOKEN not in report.text + settings.text + client.get("/api/v1/export").text
    assert conn.execute("SELECT count(*) FROM items WHERE platform='x'").fetchone()[0] == 12


def test_since_id_is_sent_after_the_first_fetch(conn, ready):
    calls, handler = answer(2)
    mock(ready, handler)
    pipeline.refresh_source(conn, "x")
    assert all("since_id" not in r.url.params for r in calls)
    newest = [post_id(0, number * 100 + 1) for number in (1, 2, 3)]
    ready.setenv("RICHARD_FAKE_NOW", "2027-01-01T06:30:00Z")
    pipeline.refresh_source(conn, "x")
    assert [r.url.params["since_id"] for r in calls[3:]] == newest
    ready.setenv("RICHARD_FAKE_NOW", "2027-01-10T06:30:00Z")  # older than the search window
    ready.setenv("RICHARD_X_RATES_CHECKED_ON", "2027-01-10")
    pipeline.refresh_source(conn, "x")
    assert all("since_id" not in r.url.params for r in calls[6:])


def test_an_empty_answer_costs_nothing_and_keeps_the_cursor(conn, ready):
    mock(ready, answer(1)[1])
    pipeline.refresh_source(conn, "x")
    cursors = dict(conn.execute("SELECT key, value FROM app_state WHERE key LIKE 'x_since:%'").fetchall())
    mock(ready, answer(0)[1])
    pipeline.refresh_source(conn, "x")
    assert (
        dict(conn.execute("SELECT key, value FROM app_state WHERE key LIKE 'x_since:%'").fetchall())
        == cursors
    )
    assert [r["actual_usd"] for r in ledger(conn)[3:]] == [0, 0, 0]


def test_a_rate_limit_is_free_and_the_unsent_reservations_are_dropped(conn, ready):
    mock(ready, lambda request: httpx.Response(429, headers={"retry-after": "900"}))
    with pytest.raises(SourceError) as error:
        pipeline.refresh_source(conn, "x")
    assert error.value.code == "rate_limited" and not error.value.retryable
    assert [(r["actual_usd"], r["unknown_cost"]) for r in ledger(conn)] == [(0, 0)]


def test_an_ambiguous_charge_stays_reserved_and_is_not_retried(conn, ready):
    attempts = []

    def timeout(request):
        attempts.append(request)
        raise httpx.ReadTimeout("slow", request=request)

    mock(ready, timeout)
    tasks.register_handlers()
    job = jobs.enqueue(conn, "refresh_source", {"source_id": "x"})
    conn.commit()
    jobs.run_pending()
    assert jobs.get(conn, job)["state"] == "failed" and len(attempts) == 1
    assert [(r["actual_usd"], r["unknown_cost"], r["reserved_usd"]) for r in ledger(conn)] == [
        (None, 1, 0.05)
    ]
    assert usage.spent(conn, provider="x") == 0.05 and usage.unknown_charges(conn, provider="x") == 1
    row = conn.execute("SELECT next_attempt_at FROM sources WHERE id='x'").fetchone()
    assert row[0] >= "2027-01-01T06:30:00Z"  # the full daily interval, not a quick retry


def test_posts_already_paid_for_are_kept_when_a_later_call_fails(conn, ready):
    calls, handler = answer(3)

    def second_fails(request):
        return httpx.Response(500) if len(calls) == 1 else handler(request)

    def counted(request):
        response = second_fails(request)
        if response.status_code == 500:
            calls.append(request)
        return response

    mock(ready, counted)
    with pytest.raises(SourceError):
        pipeline.refresh_source(conn, "x")
    assert conn.execute("SELECT count(*) FROM items WHERE platform='x'").fetchone()[0] == 3
    assert [r["actual_usd"] for r in ledger(conn)] == [0.015, None]  # second unknown, third never sent
    assert conn.execute("SELECT last_error_code FROM sources WHERE id='x'").fetchone()[0] == "server_error"


def test_the_sample_workspace_never_seeds_or_calls_x(client, ready):
    calls, handler = answer(1)
    mock(ready, handler)
    sample = {"X-Richard-Workspace": "sample"}
    settings = client.get("/api/v1/settings", headers=sample).json()
    assert settings["x_queries"] == [] and settings["providers"]["x"]["enabled"] is False
    row = source(client, sample)
    assert row["enabled"] is False and row["state"] == "not_configured" and "sample" in row["reason"]
    assert client.post("/api/v1/sources/x/refresh", headers=sample).status_code == 409
    assert client.post("/api/v1/refresh", headers=sample).status_code == 409
    with db.connect("sample") as conn:
        conn.execute("UPDATE sources SET enabled=1 WHERE id='x'")
        conn.commit()
        with pytest.raises(SourceError):
            pipeline.refresh_source(conn, "x")
        with pytest.raises(x_billing.Refused):
            x_billing.Meter(conn).reserve(1)
        assert conn.execute("SELECT count(*) FROM app_state WHERE key LIKE 'x_since:%'").fetchone()[0] == 0
    assert calls == []
    assert client.get("/api/v1/settings").json()["x_queries"] == x_accounts.default_queries()


def test_deleting_everything_cannot_reset_the_x_cap(client, conn, ready):
    mock(ready, answer(10)[1])
    pipeline.refresh_source(conn, "x")
    client.post("/api/v1/delete", json={"scope": "all", "confirm": "DELETE"})
    assert client.get("/api/v1/usage").json()["providers"]["x"]["spent_usd"] == 0.15
    assert (
        json.dumps(client.get("/api/v1/export").json()["tables"]["usage_ledger"]).count("recent search") == 3
    )
