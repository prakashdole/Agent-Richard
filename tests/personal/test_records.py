"""Activities, projects, experiments and the library through the API."""

import json

import httpx
import pytest

from server import jobs, net
from server.personal import experiments
from server.personal.experiments_math import concepts_of, cost_formula, cost_per_million

API = "/api/v1"
BASE = {"model_name": "Nimbus 32B", "gpu": "H100", "engine": "vLLM", "hourly_cost_usd": 3.6}


def call(client, method, path, status=200, **kwargs):
    response = client.request(method, API + path, **kwargs)
    assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text}"
    return response.json()


def status_of(client, slug):
    return call(client, "GET", f"/knowledge/concepts/{slug}")["status"]


def log(client, **body):
    return call(client, "POST", "/activities", 201, json={"kind": "worked", "title": "Task", **body})


def run(client, title, expect=201, **body):
    return call(client, "POST", "/experiments", expect, json={**BASE, "title": title, **body})


def project(client, **body):
    return call(client, "POST", "/projects", 201, json={"name": "Gateway", **body})


# --- activities ----------------------------------------------------------------------------


def test_activity_crud_tags_and_evidence(client):
    made = log(client, kind="built", title="Wrote a CUDA kernel", minutes=40)
    assert made["day"] == "2026-12-31" and {c["slug"] for c in made["concepts"]} == {"gpu-kernels"}
    assert status_of(client, "gpu-kernels") == "implemented"
    path = f"/activities/{made['id']}"
    changed = call(client, "PATCH", path, json={"concepts": ["cuda"], "minutes": None})
    assert changed["minutes"] is None and [c["slug"] for c in changed["concepts"]] == ["cuda"]
    assert status_of(client, "gpu-kernels") == "unexplored" and status_of(client, "cuda") == "implemented"
    call(client, "DELETE", path)
    assert status_of(client, "cuda") == "unexplored"
    call(client, "DELETE", path, 404)


@pytest.mark.parametrize(
    "body",
    [
        {"day": "2027-01-01"},
        {"day": "31/12/2026"},
        {"project_id": "prj_x"},
        {"concepts": ["nope"]},
        {"title": ""},
        {"minutes": -1},
        {"kind": "slept"},
    ],
)
def test_activity_validation(client, body):
    call(client, "POST", "/activities", 422, json={"kind": "worked", "title": "Task", **body})


def test_heatmap_levels_are_quartiles_over_active_days(client):
    for day, count in (("2026-12-28", 1), ("2026-12-29", 2), ("2026-12-30", 3), ("2026-12-31", 8)):
        for _ in range(count):
            log(client, day=day)
    days = call(client, "GET", "/activity/heatmap", params={"from": "2026-12-27", "to": "2026-12-31"})
    assert [(d["count"], d["level"]) for d in days] == [(0, 0), (1, 1), (2, 2), (3, 3), (8, 4)]
    assert len(call(client, "GET", "/activity/heatmap")) == 371
    call(client, "GET", "/activity/heatmap", 422, params={"from": "2026-12-31", "to": "2026-01-01"})


def test_history_counts_inactive_days_only_up_to_today(client, monkeypatch):
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-30T06:00:00Z")  # Wednesday
    log(client, day="2026-12-28", minutes=30)
    log(client, day="2026-12-30", kind="studied")
    week = call(client, "GET", "/activity/history", params={"period": "week"})
    assert (week["from"], week["to"]) == ("2026-12-28", "2027-01-03")
    totals = week["totals"]
    assert (totals["count"], totals["minutes"]) == (2, 30)
    assert (totals["active_days"], totals["inactive_days"], totals["days"]) == (2, 1, 3)
    assert len(week["buckets"]) == 7 and totals["by_kind"] == {"worked": 1, "studied": 1}
    month = call(client, "GET", "/activity/history", params={"period": "month", "anchor": "2026-11-15"})
    assert (month["from"], month["to"], month["totals"]["inactive_days"]) == ("2026-11-01", "2026-11-30", 30)


def test_today_is_the_owners_local_day(client, monkeypatch):
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-30T18:45:00Z")  # 31 Dec 00:15 in Kolkata
    assert log(client)["day"] == "2026-12-31"


# --- experiments ------------------------------------------------------------------------------


def test_cost_formula_needs_both_inputs():
    # 3.6 USD/hour at 1,000 tokens/s = 3.6 M tokens/hour = 1 USD per million.
    assert cost_per_million(3.6, 1000) == 1.0
    assert cost_per_million(None, 1000) is None and cost_per_million(3.6, None) is None
    assert cost_per_million(0, 1000) == 0.0
    steps = cost_formula(3.6, 1000)["steps"]
    assert [s["value"] for s in steps] == [3.6, 3600000, 1.0] and cost_formula(None, 5) is None


def test_explicit_concept_rules():
    found = concepts_of(
        {
            "engine": "vLLM",
            "quantisation": "AWQ",
            "gpu": "H100",
            "concurrency": 8,
            "aggregate_tps": 10,
            "spec_decoding": {"method": "EAGLE", "draft_model": "d"},
        }
    )
    expected = {"vllm", "quantisation", "awq", "speculative-decoding", "eagle", "draft-models", "batching"}
    assert expected <= set(found)
    assert "speculative-acceptance-algorithm" not in found  # no acceptance rate was recorded
    assert concepts_of({"quantisation": "fp16", "spec_decoding": {"method": "none"}}) == []


def test_experiments_cost_bests_and_previous(client):
    first = run(client, "A", run_at="2026-12-01", aggregate_tps=1000, ttft_ms=300, concurrency=8)
    assert first["cost_per_million_tokens"] == 1.0 and first["personal_bests"] == [] and not first["previous"]
    assert first["cost_formula"]["formula"].startswith("hourly cost")
    second = run(client, "B", run_at="2026-12-10", aggregate_tps=2000, ttft_ms=500, concurrency=32)
    failed = run(client, "C", run_at="2026-12-20", status="failed", failure_reason="OOM", aggregate_tps=9000)
    shown = call(client, "GET", f"/experiments/{second['id']}")
    assert shown["previous"]["id"] == first["id"]
    assert set(shown["personal_bests"]) == {"aggregate_tps", "cost_per_million_tokens"}
    assert call(client, "GET", f"/experiments/{first['id']}")["personal_bests"] == ["ttft_ms"]
    assert call(client, "GET", f"/experiments/{failed['id']}")["personal_bests"] == []
    bests = call(client, "GET", "/experiments/bests")
    best = next(b for b in bests if b["metric"] == "aggregate_tps")
    assert (best["value"], best["runs"], best["experiment"]["id"]) == (2000, 2, second["id"])


def test_experiment_comparison_and_warnings(client):
    first = run(client, "A", aggregate_tps=1000, ttft_ms=300, concurrency=8)
    second = run(client, "B", aggregate_tps=2000, ttft_ms=500, concurrency=32)
    other = run(client, "D", gpu="RTX 4090", aggregate_tps=100)
    ids = f"{first['id']},{second['id']}"
    same = call(client, "GET", "/experiments/compare", params={"ids": ids})
    assert same["comparable"] and {d["field"] for d in same["differences"]} == {"concurrency"}
    metric = {m["name"]: m for m in same["metrics"]}
    assert metric["aggregate_tps"]["best_index"] == 1 and metric["ttft_ms"]["best_index"] == 0
    assert metric["prefill_tps"]["values"] == [None, None] and metric["prefill_tps"]["best_index"] is None
    assert any("Concurrency" in w for w in same["warnings"])
    ids = f"{first['id']},{other['id']}"
    mixed = call(client, "GET", "/experiments/compare", params={"ids": ids})
    assert not mixed["comparable"] and mixed["warnings"]
    call(client, "GET", "/experiments/compare", 422, params={"ids": first["id"]})


def test_experiment_records_activity_and_demonstrated_evidence(client):
    made = run(client, "Spec run", aggregate_tps=10, spec_decoding={"method": "EAGLE"})
    assert status_of(client, "speculative-decoding") == "applied"
    assert [a["kind"] for a in call(client, "GET", "/activities")["items"]] == ["experimented"]
    call(client, "PATCH", f"/experiments/{made['id']}", json={"spec_decoding": None})
    assert status_of(client, "speculative-decoding") == "unexplored"
    call(client, "DELETE", f"/experiments/{made['id']}")
    assert status_of(client, "vllm") == "unexplored"
    assert call(client, "GET", "/activities")["total"] == 0


def test_failed_run_needs_a_reason_and_demonstrates_nothing(client):
    run(client, "F", 422, status="failed")
    run(client, "F", status="failed", failure_reason="did not load")
    assert status_of(client, "vllm") == "explored"
    run(client, "future", 422, run_at="2027-02-01")


def test_runs_without_model_gpu_and_engine_are_never_grouped():
    assert experiments.group_key({"model_name": "m", "gpu": "g", "engine": None}) is None
    assert experiments.group_key({"model_name": "M ", "gpu": "G", "engine": "E"}) == ("m", "g", "e")


# --- projects ----------------------------------------------------------------------------------


def test_project_events_history_and_counts(client):
    made = project(client, technologies=["vLLM"], repos=["https://github.com/pk/gateway.git"], stage="design")
    assert made["repos"] == ["pk/gateway"] and made["ai_share"]["estimate"] is None
    assert "Not enough records" in made["ai_share"]["basis"]
    path = f"/projects/{made['id']}"
    call(client, "POST", f"{path}/events", 201, json={"kind": "problem", "title": "OOM in KV cache"})
    pending = {"kind": "pending_decision", "title": "One card or two"}
    shown = call(client, "POST", f"{path}/events", 201, json=pending)
    assert (shown["open_problems"], shown["pending_decisions"]) == (1, 1)
    problem = next(e for e in shown["events"] if e["kind"] == "problem")
    done = call(client, "PATCH", f"{path}/events/{problem['id']}", json={"state": "done"})
    assert done["open_problems"] == 0
    kinds = sorted(a["kind"] for a in call(client, "GET", "/activities")["items"])
    assert kinds == ["problem", "solved"]
    changed = call(client, "PATCH", path, json={"status": "completed", "ai_share_owner": 0.4})
    assert changed["ai_share"]["owner_value"] == 0.4
    assert any("completed" in h["change"] for h in changed["history"])
    assert "kv-cache" in {c["slug"] for c in changed["concepts"]}
    call(client, "POST", "/projects", 422, json={"name": "Bad", "repos": ["a/.."]})
    call(client, "DELETE", path)
    assert call(client, "GET", "/activities")["total"] == 0


def test_technologies_need_recorded_work_to_count_as_implemented(client):
    pid = project(client, technologies=["SGLang"])["id"]
    assert status_of(client, "sglang") == "explored"
    log(client, kind="built", title="Router", project_id=pid)
    assert status_of(client, "sglang") == "implemented"
    project(client, name="Idea", status="idea", technologies=["Triton kernel"])
    assert status_of(client, "triton") == "explored"


def commit(sha, message, date, url=None):
    return {
        "sha": sha,
        "html_url": url or f"https://github.com/pk/gateway/commit/{sha}",
        "commit": {"message": message, "author": {"name": "PK", "date": date}},
    }


COMMITS = [
    commit("a1", "Add prefix caching\n\nbody", "2026-12-30T10:00:00Z"),
    commit("b2", "Fix", "2026-12-30T11:00:00Z"),
    commit("c3", "x", "2026-12-30T12:00:00Z", "https://evil.test/c3"),
]


def test_commit_sync(client, monkeypatch):
    seen = []

    def handler(request):
        seen.append((str(request.url), request.headers.get("authorization")))
        return httpx.Response(200, content=json.dumps(COMMITS))

    pid = project(client, repos=["pk/gateway"])["id"]
    monkeypatch.setenv("RICHARD_OFFLINE", "0")
    monkeypatch.setenv("RICHARD_GITHUB_TOKEN", "test-token-not-real")
    monkeypatch.setattr(net, "_transport", httpx.MockTransport(handler))
    job = call(client, "POST", f"/projects/{pid}/sync", 202)
    jobs.run_pending()
    assert call(client, "GET", f"/jobs/{job['job_id']}")["state"] == "succeeded"
    assert seen[0][0].startswith("https://api.github.com/repos/pk/gateway/commits")
    assert seen[0][1] == "Bearer test-token-not-real"
    shown = call(client, "GET", f"/projects/{pid}")
    assert [c["message"] for c in shown["commits"]] == ["Fix", "Add prefix caching"]
    assert shown["last_activity_at"] == "2026-12-30T11:00:00Z"
    activity = call(client, "GET", "/activities")["items"]
    assert [a["title"] for a in activity] == ["2 commits in pk/gateway"]
    # Syncing again adds nothing, and a commit message never demonstrates a concept.
    call(client, "POST", f"/projects/{pid}/sync", 202)
    jobs.run_pending()
    assert len(call(client, "GET", "/activities")["items"]) == 1
    assert status_of(client, "prefix-caching") == "explored"


def test_commit_sync_offline_says_so(client):
    pid = project(client, repos=["pk/gateway"])["id"]
    job = call(client, "POST", f"/projects/{pid}/sync", 202)
    jobs.run_pending()
    state = call(client, "GET", f"/jobs/{job['job_id']}")
    assert state["state"] == "failed" and "offline" in state["error"]["message"].lower()
    bare = project(client, name="No repo")["id"]
    call(client, "POST", f"/projects/{bare}/sync", 422)


# --- library ------------------------------------------------------------------------------------


def test_resources_tags_reading_and_history(client):
    url = "https://example.com/kv-cache-design"
    made = call(client, "POST", "/resources", 201, json={"kind": "article", "url": url, "tags": ["serving"]})
    assert made["title"] == "example.com/kv-cache-design" and made["auto_tags"] == ["kv-cache"]
    assert made["read_status"] == "unread" and status_of(client, "kv-cache") == "encountered"
    path = f"/resources/{made['id']}"
    read = call(client, "PATCH", path, json={"read_status": "read"})
    assert read["read_at"] and [h["status"] for h in read["read_history"]] == ["read"]
    assert status_of(client, "kv-cache") == "explored"  # reading is inferred familiarity, no more
    titles = [a["title"] for a in call(client, "GET", "/activities")["items"]]
    assert titles == [f"Read: {made['title']}"]
    untagged = call(client, "PATCH", path, json={"auto_tags": []})
    assert untagged["auto_tags"] == [] and status_of(client, "kv-cache") == "unexplored"
    edited = call(client, "PATCH", path, json={"annotations": "more on the KV cache"})
    assert edited["auto_tags"] == []  # a rejected tag does not come back
    assert call(client, "GET", "/resources", params={"tag": "serving"})["total"] == 1
    assert call(client, "GET", "/resources", params={"read_status": "unread"})["total"] == 0


@pytest.mark.parametrize(
    "url",
    [
        "https://www.instagram.com/p/x",
        "https://instagr.am/x",
        "https://ig.me/x",
        "javascript:alert(1)",
        "https://user:pw@example.com/",
    ],
)
def test_resource_links_are_checked(client, url):
    call(client, "POST", "/resources", 422, json={"kind": "bookmark", "url": url})


def test_saving_a_development_twice_keeps_one_item(client, conn):
    conn.execute(
        "INSERT INTO developments(id, kind, title, primary_url, first_seen_at, last_updated_at, event_at) "
        "VALUES ('dev_1','paper','A paper','https://example.com/p','2026-12-30T00:00:00Z',"
        "'2026-12-30T00:00:00Z','2026-12-30T00:00:00Z')"
    )
    conn.commit()
    body = {"kind": "paper", "development_id": "dev_1"}
    first = call(client, "POST", "/resources", 201, json=body)
    assert first["title"] == "A paper" and first["url"] == "https://example.com/p"
    assert call(client, "POST", "/resources", 201, json=body)["id"] == first["id"]
