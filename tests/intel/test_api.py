"""Every B endpoint exists with a response model; filters work; home and briefing compose."""

import pytest

from server.intel import pipeline
from server.intel.adapters import Batch, Item
from server.intel.shapes import CONFIG_KEYS

SAMPLE = {"X-Richard-Workspace": "sample"}
# CONTRACT §9, worker B (system and intelligence).
CONTRACT = """
GET /health; GET /home; POST /visit; GET /briefing; GET /search; GET /settings; PATCH /settings; GET /sources;
PATCH /sources/{source_id}; POST /sources/{source_id}/refresh; POST /refresh; GET /jobs; GET /jobs/{job_id};
POST /jobs/{job_id}/cancel; GET /usage; GET /alerts; POST /alerts/{alert_id}/seen; POST /alerts/seen;
POST /marks; GET /notes; POST /notes; PATCH /notes/{note_id}; DELETE /notes/{note_id}; GET /export;
POST /export; POST /restore; POST /delete;
GET /intel/developments; GET /intel/developments/{dev_id}; POST /intel/developments/merge;
POST /intel/developments/{dev_id}/split; POST /intel/developments/{dev_id}/undo; POST /intel/manual;
GET /intel/models; GET /intel/models/{model_id}; PATCH /intel/models/{model_id}; GET /intel/capabilities;
GET /intel/capabilities/{capability_id}; POST /intel/capabilities; PATCH /intel/capabilities/{capability_id};
GET /intel/papers; GET /intel/papers/{paper_id}; GET /intel/technologies; GET /intel/technologies/{technology_id};
GET /intel/benchmarks; GET /intel/benchmarks/results; POST /intel/benchmarks/results; GET /intel/compare;
GET /intel/engines; GET /intel/repos; GET /intel/repos/{owner}/{name}; GET /intel/prices;
GET /intel/prices/history; GET /intel/prices/changes; GET /intel/prices/cheapest; POST /intel/selfhost-estimate;
GET /intel/companies; GET /intel/companies/{company_id}; GET /intel/watchlists; POST /intel/watchlists;
PATCH /intel/watchlists/{watchlist_id}; DELETE /intel/watchlists/{watchlist_id}
"""


def test_every_contract_endpoint_is_declared_with_a_response_model(client):
    spec = client.get("/api/v1/openapi.json").json()["paths"]
    wanted = [line.strip() for line in CONTRACT.replace("\n", " ").split(";") if line.strip()]
    assert len(wanted) == 62
    for entry in wanted:
        method, path = entry.split()
        operation = spec.get("/api/v1" + path, {}).get(method.lower())
        assert operation, f"{entry} is missing"
        success = next(v for k, v in operation["responses"].items() if k.startswith("2"))
        schema = success["content"]["application/json"]["schema"]
        assert schema and ("$ref" in schema or schema.get("type") == "array"), entry


def test_every_query_filter_keeps_its_own_name(client):
    """A shared Query object once renamed every filter to `q`."""
    spec = client.get("/api/v1/openapi.json").json()["paths"]
    names = [p["name"] for p in spec["/api/v1/intel/developments"]["get"]["parameters"] if p["in"] == "query"]
    for wanted in ("q", "from", "to", "topic", "source", "company", "model", "kind", "sort", "saved",
                   "include_hidden", "new_since_visit", "limit", "cursor"):  # fmt: skip
        assert wanted in names, wanted


def test_empty_owner_home_is_honest(client):
    client.post("/api/v1/visit")
    home = client.get("/api/v1/home").json()
    assert home["workspace"] == "owner" and home["timezone"] == "Asia/Kolkata" and home["day"] == "2026-12-31"
    assert home["since"] == {
        "previous_visit_at": None, "window_from": "2026-12-28T06:30:00Z", "first_visit": True,
        "count": 0, "by_kind": {}, "top": [],
    }  # fmt: skip
    assert (
        home["today"] == {"top": [], "watch": []} and home["new_models"] == [] and home["capabilities"] == []
    )
    assert home["alerts"] == [] and home["sources"]["ok"] == 0 and home["sources"]["last_success_at"] is None
    assert home["sources"]["not_configured"] == 3 and home["watchlist"]["watchlists"][0]["id"] == "wl_default"
    for period in ("day", "week", "month"):
        briefing = client.get(f"/api/v1/briefing?period={period}")
        assert briefing.status_code == 200 and briefing.json()["intel"]["top"] == []


@pytest.fixture
def sample(client):
    home = client.get("/api/v1/home", headers=SAMPLE)
    assert home.status_code == 200
    return home.json()


def test_sample_home_is_labelled_and_populated(sample):
    titles = [d["title"] for d in sample["today"]["top"] + sample["today"]["watch"] + sample["since"]["top"]]
    assert titles and all(t.startswith("[Sample]") for t in titles)
    assert sample["since"]["count"] > 5 and sample["since"]["previous_visit_at"]
    assert sample["new_models"] and sample["capabilities"] and sample["trending"]["papers"]
    assert any(t["trend"] == "rising" for t in sample["trending"]["technologies"])
    assert sample["watchlist"]["entries"] and {a["kind"] for a in sample["alerts"]} >= {
        "breaking",
        "price_drop",
    }
    assert sample["sources"]["failing"] == 1 and sample["relevant"] and sample["missed"]
    assert all(d["watch_only"] for d in sample["today"]["watch"])
    assert not any(d["watch_only"] for d in sample["today"]["top"])
    assert {d["evidence"] for d in sample["today"]["watch"]} <= {
        "rumour",
        "disputed",
        "unverified",
        "demo_only",
    }


def test_the_first_visit_counts_what_today_lists(client, conn):
    def entry(number, published):
        return Item(native_id=str(number), url=f"https://openai.com/index/note-{number}",
                    title=f"Introducing GPT-{number} mini", summary="We are releasing it today.",
                    published_at=published, platform="company", item_type="announcement")  # fmt: skip

    fresh = [entry(n, "2026-12-31T02:00:00Z") for n in range(6)]
    old = entry(9, "2026-12-25T02:00:00Z")  # outside the window
    pipeline.ingest(conn, "openai-news", Batch(items=[*fresh, old]))
    conn.commit()
    client.post("/api/v1/visit")
    first = client.get("/api/v1/home").json()["since"]
    assert first["first_visit"] and first["previous_visit_at"] is None
    assert first["window_from"] == "2026-12-29T18:30:00Z"  # the last 36 hours
    assert first["count"] == 6 and first["by_kind"] == {"model_release": 6} and len(first["top"]) == 6

    conn.execute(
        "INSERT OR REPLACE INTO app_state(key, value) VALUES ('previous_visit_at', '2026-12-31T06:00:00Z')"
    )
    conn.commit()
    later = client.get("/api/v1/home").json()["since"]
    assert not later["first_visit"] and later["window_from"] == later["previous_visit_at"]
    # Everything first seen after that visit and at most 3 days old, as before.
    assert later["count"] == 6 and later["by_kind"] == {"model_release": 6}


def news(conn):
    """Models, papers and a funding story, two hours to six days old."""

    def model(number, published):
        return Item(native_id=f"m{number}", url=f"https://openai.com/index/note-{number}",
                    title=f"Introducing GPT-{number} mini", summary="We are releasing it today.",
                    published_at=published, platform="company", item_type="announcement")  # fmt: skip

    def paper(number, title, published):
        return Item(native_id=f"2612.0000{number}", url=f"https://arxiv.org/abs/2612.0000{number}",
                    title=title, summary="We study a thing.", published_at=published, platform="arxiv",
                    item_type="paper")  # fmt: skip

    two_hours = "2026-12-31T04:30:00Z"
    funding = Item(native_id="f1", url="https://openai.com/index/funding", title="Acme raises $40 million",
                   summary="A Series A funding round.", published_at=two_hours, platform="company",
                   item_type="announcement")  # fmt: skip
    models = [model(1, two_hours), model(2, two_hours), model(3, two_hours), model(4, "2026-12-28T08:30:00Z")]
    pipeline.ingest(conn, "openai-news", Batch(items=[*models, funding]))
    papers = [paper(1, "Sparse kernels for attention", two_hours),
              paper(2, "Grokking in tiny transformers", two_hours),
              paper(3, "A survey of tokenisers", "2026-12-29T06:30:00Z"),
              paper(4, "Old notes on pruning", "2026-12-25T06:30:00Z")]  # fmt: skip
    pipeline.ingest(conn, "hf-daily-papers", Batch(items=papers))
    conn.commit()


def counts_matching_the_feed(client):
    """Today's counts, after checking they are what the filtered feed and the flag say."""
    since = client.get("/api/v1/home").json()["since"]

    def feed(query):
        return client.get(f"/api/v1/intel/developments?limit=200{query}").json()

    listed = feed("&new_since_visit=1")
    assert listed["total"] == since["count"] and all(d["is_new_since_visit"] for d in listed["items"])
    assert sum(d["is_new_since_visit"] for d in feed("")["items"]) == since["count"]
    for kind, number in since["by_kind"].items():
        assert feed(f"&new_since_visit=1&kind={kind}")["total"] == number, kind
    return since


def test_first_visit_counts_are_the_new_since_visit_feed(client, conn):
    news(conn)
    client.post("/api/v1/visit")
    since = counts_matching_the_feed(client)
    # Six in the last 36 hours; a kind with fewer than five does not widen its own window.
    assert since["by_kind"] == {"model_release": 3, "paper": 2, "industry": 1}


def test_later_visit_counts_are_the_new_since_visit_feed(client, conn):
    news(conn)
    conn.execute(
        "INSERT OR REPLACE INTO app_state(key, value) VALUES ('previous_visit_at', '2026-12-30T06:30:00Z')"
    )
    # One was already seen before that visit, and the owner hid the funding story.
    conn.execute(
        "UPDATE developments SET first_seen_at='2026-12-29T00:00:00Z' WHERE title='Introducing GPT-1 mini'"
    )
    conn.execute(
        "INSERT INTO marks(entity_type, entity_id, hidden, updated_at) "
        "SELECT 'development', id, 1, '2026-12-31T06:30:00Z' FROM developments WHERE kind='industry'"
    )
    conn.commit()
    since = counts_matching_the_feed(client)
    # Unlike `from=`, the rule keeps backlog up to 3 days old and drops what was already seen.
    assert since["by_kind"] == {"model_release": 3, "paper": 3} and since["count"] == 6
    dated = client.get(f"/api/v1/intel/developments?from={since['window_from']}").json()
    assert dated["total"] == 5


def test_the_sample_workspace_shows_a_community_model(client, sample):
    models = client.get("/api/v1/intel/models?community=1", headers=SAMPLE).json()["items"]
    assert [m["name"] for m in models] == ["Finch 3B (sample)"]
    assert "Finch 3B (sample)" in [m["name"] for m in sample["new_models"]]
    assert sample["new_models"][-1]["community"] and not sample["new_models"][0]["community"]


def test_the_sample_discussion_has_a_mixed_reaction_from_the_lexicon(client, sample):
    found = client.get("/api/v1/intel/developments?kind=social", headers=SAMPLE).json()["items"]
    assert found and all(d["sentiment"] == "mixed" for d in found)
    assert "rumour" in found[0]["subkinds"] and found[0]["evidence"] == "rumour"


def test_sample_never_touches_the_owner_workspace(client, sample):
    owner = client.get("/api/v1/intel/developments").json()
    assert owner["total"] == 0 and client.get("/api/v1/intel/models").json()["total"] == 0
    assert client.get("/api/v1/intel/prices").json()["total"] == 0
    assert client.post("/api/v1/refresh", headers=SAMPLE).json()["code"] == "sample_workspace"


def test_filters_sorting_paging_and_search(client, sample):
    def get(query):
        response = client.get(f"/api/v1/intel/developments?{query}", headers=SAMPLE)
        assert response.status_code == 200, query
        return response.json()

    everything = get("limit=200")
    assert everything["total"] == len(everything["items"]) > 20
    assert 0 < get("kind=paper")["total"] < everything["total"]
    assert get("kind=paper,pricing")["total"] == get("kind=paper")["total"] + get("kind=pricing")["total"]
    assert get("topic=speculative-decoding")["total"] > 3
    assert get("company=quillon-labs")["total"] >= 2
    assert get("source=sample-community")["total"] >= 3
    assert get("evidence=rumour")["total"] == 1
    assert get("q=SampleServe")["total"] == 1
    assert get("from=2026-12-31&to=2026-12-31")["total"] < everything["total"]
    newest = [d["published_at"] for d in get("sort=newest&limit=10")["items"]]
    assert newest == sorted(newest, reverse=True)
    important = [d["global_score"] for d in get("sort=importance&limit=10")["items"]]
    assert important == sorted(important, reverse=True)
    first = get("limit=5&sort=newest")
    second = get(f"limit=5&sort=newest&cursor={first['next_cursor']}")
    assert not {d["id"] for d in first["items"]} & {d["id"] for d in second["items"]}
    assert client.get("/api/v1/intel/developments?cursor=zzz", headers=SAMPLE).status_code == 422
    hits = client.get("/api/v1/search?q=nimbus&types=model", headers=SAMPLE).json()["items"]
    assert hits and all(h["entity_type"] == "model" and h["route"].startswith("/ai/models/") for h in hits)


def test_development_detail_explains_itself(client, sample):
    top = sample["today"]["top"][0]
    detail = client.get(f"/api/v1/intel/developments/{top['id']}", headers=SAMPLE).json()
    assert len(detail["factors"]) == 8 and detail["weights"]["personal_relevance"] == 1.0
    assert detail["claims"] and detail["sources"] and detail["versions"]
    assert detail["sources"][0]["role"] == "origin" and detail["personal_links"]
    assert client.get("/api/v1/intel/developments/dev_nope", headers=SAMPLE).status_code == 404


def test_comparison_marks_missing_and_non_comparable_cells(client, sample):
    models = {m["name"]: m["id"] for m in client.get("/api/v1/intel/models", headers=SAMPLE).json()["items"]}
    ids = ",".join(models[n] for n in ("Nimbus 32B", "Nimbus 32B v2", "Quill-7 Reason"))
    comparison = client.get(f"/api/v1/intel/compare?models={ids}", headers=SAMPLE).json()
    rows = {r["benchmark"]["id"]: r for r in comparison["rows"]}
    assert rows["gpqa"]["comparable"] is False
    assert any(d.startswith("Reasoning budget differs") for d in rows["gpqa"]["differences"])
    assert any(d.startswith("Reporter differs") for d in rows["gpqa"]["differences"])
    assert rows["swe-bench"]["comparable"] is True
    assert rows["swe-bench"]["cells"][2]["result"] is None
    assert "No result for Quill-7 Reason" in rows["swe-bench"]["differences"]
    change = next(d for d in comparison["derived"] if d["label"].startswith("SWE-bench: change"))
    assert change["unit"] == "percentage points" and change["values"] == [0.0, 9.0, None]
    relative = next(d for d in comparison["derived"] if d["label"].startswith("SWE-bench: relative"))
    assert relative["values"] == [0.0, 21.4, None] and "÷" in relative["formula"]
    assert any("per dollar" in d["label"] for d in comparison["derived"]) is False  # no prices on facts
    assert comparison["warnings"]
    assert client.get("/api/v1/intel/compare?models=", headers=SAMPLE).status_code == 422
    assert client.get("/api/v1/intel/compare?models=mdl_nope", headers=SAMPLE).status_code == 404
    assert set(rows["gpqa"]["cells"][0]["result"]["config"]) == set(CONFIG_KEYS)


def test_manual_scores_need_a_source(client, sample):
    model = client.get("/api/v1/intel/models", headers=SAMPLE).json()["items"][0]["id"]
    body = {"benchmark_id": "gpqa", "model_id": model, "score": 50, "reported_by": "independent",
            "source_name": "Card", "source_url": "https://example.org/card"}  # fmt: skip
    assert client.post("/api/v1/intel/benchmarks/results", json=body, headers=SAMPLE).status_code == 201
    for bad in ({"source_url": "http://example.org"}, {"score": 140}, {"benchmark_id": "nope"},
                {"config": {"colour": "red"}}):  # fmt: skip
        response = client.post("/api/v1/intel/benchmarks/results", json=body | bad, headers=SAMPLE)
        assert response.status_code == 422, bad


def test_selfhost_estimate_shows_its_formula(client):
    body = {"gpu_hourly_usd": 2.0, "aggregate_tps": 1000, "utilisation": 0.5}
    estimate = client.post("/api/v1/intel/selfhost-estimate", json=body).json()
    assert estimate["cost_per_1m_usd"] == pytest.approx(2 / (1000 * 3600 * 0.5) * 1e6, abs=1e-6)
    assert [s["unit"] for s in estimate["steps"]] == ["tokens/hour", "USD per 1M tokens"]
    assert estimate["api_comparison"] == [] and estimate["caveats"]
    for bad in ({"utilisation": 0}, {"aggregate_tps": 0}, {"gpu_hourly_usd": -1}):
        assert client.post("/api/v1/intel/selfhost-estimate", json=body | bad).status_code == 422


def test_companies_and_watchlists(client):
    created = client.post("/api/v1/intel/companies", json={"name": "Example Labs", "kind": "lab"})
    assert created.status_code == 201 and created.json()["id"] == "example-labs"
    assert client.post("/api/v1/intel/companies", json={"name": "Example Labs"}).status_code == 409
    patched = client.patch("/api/v1/intel/companies/example-labs", json={"watched": False}).json()
    assert patched["watched"] is False
    detail = client.get("/api/v1/intel/companies/openai").json()
    assert (
        detail["company"]["id"] == "openai"
        and detail["timeline"] == []
        and detail["research_directions"] == []
    )
    bad = client.post("/api/v1/intel/watchlists", json={"name": "x", "companies": ["nobody"]})
    assert bad.status_code == 422
    made = client.post(
        "/api/v1/intel/watchlists", json={"name": "Mine", "companies": ["example-labs"]}
    ).json()
    assert made["notify"]["breaking"] is True
    changed = client.patch(f"/api/v1/intel/watchlists/{made['id']}", json={"topics": ["kv-cache"]}).json()
    assert changed["topics"] == ["kv-cache"] and changed["companies"] == ["example-labs"]
    assert client.delete(f"/api/v1/intel/watchlists/{made['id']}").json() == {"deleted": True}
    assert client.delete(f"/api/v1/intel/watchlists/{made['id']}").status_code == 404


def test_owner_capability_and_source_settings(client):
    created = client.post(
        "/api/v1/intel/capabilities",
        json={"title": "Solved an open problem", "category": "math_solution", "evidence": "demo_only"},
    ).json()
    assert created["credibility"] == "low" and created["reproduced"] == "unknown" and created["model"] is None
    updated = client.patch(
        f"/api/v1/intel/capabilities/{created['id']}",
        json={"evidence": "independent_test", "reproduced": "yes"},
    ).json()
    assert updated["credibility"] == "high" and updated["title"] == "Solved an open problem"
    assert client.get("/api/v1/intel/capabilities").json()["total"] == 1
    source = client.patch("/api/v1/sources/arxiv", json={"enabled": False, "interval_minutes": 60}).json()
    assert source["state"] == "disabled" and source["interval_minutes"] == 60
    assert client.patch("/api/v1/sources/openreview", json={"enabled": True}).status_code == 409
    states = {s["id"]: s["state"] for s in client.get("/api/v1/sources").json()["items"]}
    assert states["x"] == states["reddit"] == states["openreview"] == "not_configured"
    assert states["youtube-yannic-kilcher"] == "disabled" and states["openai-news"] == "never_run"


def test_settings_validation(client):
    response = client.patch("/api/v1/settings", json={"timezone": "Mars/Base", "workspace": "sample"})
    assert response.status_code == 422 and set(response.json()["fields"]) == {"timezone", "workspace"}
    assert client.patch("/api/v1/settings", json={"ranking_weights": {"credibility": 2}}).status_code == 422
    good = client.patch("/api/v1/settings", json={"ranking_weights": {"urgency": 0.5}}).json()
    assert good["ranking_weights"]["urgency"] == 0.5 and good["ranking_weights"]["personal_relevance"] == 1.0
    assert good["external_processing"] is False and good["providers"]["fireworks"]["monthly_cap_usd"] == 0
    assert good["social"] == {"x": {"configured": False, "enabled": False},
                              "reddit": {"mode": "off", "configured": False}}  # fmt: skip
