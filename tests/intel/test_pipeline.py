"""Grouping, merge and split, evidence, claims, entities, prices and source refresh."""

import json
from pathlib import Path

import httpx

from server import db, jobs, net
from server.intel import catalog, entities, group, pipeline, tasks, technologies
from server.intel.adapters import Batch, Item
from server.intel.context import Context
from server.intel.developments import refresh

FIXTURES = Path(__file__).parents[1] / "fixtures" / "intel"
OFFICIAL = "https://openai.com/index/introducing-gpt-7"


def item(native="1", url=OFFICIAL, title="Introducing GPT-7", **kwargs) -> Item:
    values = {
        "summary": "We are releasing GPT-7 today.",
        "published_at": "2026-12-31T02:00:00Z",
        "platform": "company",
        "item_type": "announcement",
    }
    return Item(native_id=native, url=url, title=title, **{**values, **kwargs})


def post(native, title, target=None, **kwargs) -> Item:
    return item(
        native,
        f"https://news.ycombinator.com/item?id={native}",
        title,
        summary=kwargs.pop("summary", None),
        platform="hackernews",
        item_type="post",
        raw={"target": target} if target else {},
        **kwargs,
    )


def ingest(conn, source, *items):
    pipeline.ingest(conn, source, Batch(items=list(items)))
    conn.commit()


def developments(conn):
    return conn.execute(
        "SELECT * FROM developments WHERE status='active' ORDER BY first_seen_at, id"
    ).fetchall()


def roles(conn, dev_id):
    return sorted((i["role"], i["independent"]) for i in group.items_of(conn, dev_id))


def test_same_link_is_one_development_and_reposts_never_raise_evidence(conn):
    ingest(conn, "openai-news", item())
    ingest(
        conn,
        "hacker-news",
        post("2", "GPT-7 is here", OFFICIAL + "?utm_source=hn", engagement={"hn_points": 900}),
    )
    ingest(conn, "hacker-news", post("3", "Discussion: GPT-7", OFFICIAL))
    (dev,) = developments(conn)
    assert dev["evidence"] == "author_report" and dev["kind"] == "model_release"
    assert dev["title"] == "Introducing GPT-7"
    assert roles(conn, dev["id"]) == [("origin", 0), ("repost", 0), ("repost", 0)]
    assert json.loads(dev["entities_json"])["independent_count"] == 0


def test_the_authors_page_takes_over_from_an_earlier_post(conn):
    ingest(conn, "hacker-news", post("2", "GPT-7 is here", OFFICIAL))
    (first,) = developments(conn)
    assert first["evidence"] == "author_report"  # the link is the author's own page
    ingest(conn, "openai-news", item())
    (dev,) = developments(conn)
    assert dev["id"] == first["id"] and dev["title"] == "Introducing GPT-7"
    assert roles(conn, dev["id"]) == [("origin", 0), ("repost", 0)]


def test_arxiv_id_joins_the_feed_and_the_daily_list(conn):
    abstract = "We propose a draft-model method. We show 2x throughput on H100. However it needs memory."
    first = item("2612.00001", "https://arxiv.org/abs/2612.00001", "Fast drafting", summary=abstract,
                 platform="arxiv", item_type="paper", raw={"authors": ["A"]})  # fmt: skip
    daily = item("2612.00001", "https://arxiv.org/abs/2612.00001", "Fast drafting", summary=abstract,
                 platform="huggingface", item_type="paper", engagement={"hf_upvotes": 40},
                 raw={"code_url": "https://github.com/a/b", "org": "Some Lab"})  # fmt: skip
    ingest(conn, "hf-daily-papers", daily)
    pipeline.ingest(conn, "arxiv", Batch(items=[first]))
    conn.commit()
    (dev,) = developments(conn)
    paper = conn.execute("SELECT * FROM papers").fetchone()
    assert dev["kind"] == "paper" and paper["arxiv_id"] == "2612.00001"
    assert paper["code_url"] == "https://github.com/a/b" and json.loads(paper["labs_json"]) == ["Some Lab"]
    report = json.loads(paper["report_json"])
    assert report["what_changed"].startswith("We propose") and report["main_finding"].startswith("We show")
    assert report["limitations"].startswith("However") and report["significance"] is None
    assert json.loads(paper["trending_json"])["hf_upvotes"] == 40


def test_reproduction_and_dispute_change_the_evidence(conn):
    ingest(conn, "openai-news", item())
    tested = post("4", "We reproduced the GPT-7 result on H100", OFFICIAL, author="lab",
                  summary="We tested 200 prompts.")  # fmt: skip
    ingest(conn, "hacker-news", tested)
    (dev,) = developments(conn)
    assert dev["evidence"] == "independent_test" and ("replication", 1) in roles(conn, dev["id"])
    ingest(conn, "hacker-news", post("5", "Failed to reproduce the GPT-7 claim", OFFICIAL, author="other"))
    (dev,) = developments(conn)
    assert dev["evidence"] == "disputed"
    changes = [r[0] for r in conn.execute("SELECT change FROM development_versions")]
    assert any("Evidence changed from independent_test to disputed" in c for c in changes)
    claim = conn.execute("SELECT * FROM claims").fetchone()
    assert claim["counterevidence"] == "Failed to reproduce the GPT-7 claim"


def test_rumours_are_labelled(conn):
    ingest(conn, "hacker-news", post("6", "Rumor: OpenAI reportedly preparing GPT-8"))
    (dev,) = developments(conn)
    assert dev["evidence"] == "rumour" and "rumour" in json.loads(dev["subkinds_json"])


def test_similar_titles_merge_as_a_suggestion_but_versions_do_not(conn):
    ingest(conn, "hacker-news", post("7", "Qwen 4.5 open weights model released with sparse attention"))
    ingest(conn, "hacker-news", post("8", "Qwen 4.5 open weights model with sparse attention is released"))
    (dev,) = developments(conn)
    assert [i["suggested"] for i in group.items_of(conn, dev["id"])] == [0, 1]
    ingest(conn, "hacker-news", post("9", "Qwen 4.7 open weights model released with sparse attention"))
    ingest(conn, "hacker-news", post("10", "Qwen 4 open weights model released with sparse attention"))
    ingest(conn, "hacker-news", post("11", "Qwen 5 open weights model released with sparse attention"))
    assert len(developments(conn)) == 4


def test_merge_split_and_undo(client, conn):
    ingest(conn, "openai-news", item())
    ingest(conn, "vllm-blog", item("2", "https://vllm.ai/blog/serving", "Serving notes for large models"))
    first, second = (d["id"] for d in developments(conn))
    merged = client.post("/api/v1/intel/developments/merge", json={"ids": [first, second]})
    assert merged.status_code == 200 and merged.json()["source_count"] == 2 and merged.json()["can_undo"]
    assert client.get(f"/api/v1/intel/developments/{second}").json()["id"] == first
    undone = client.post(f"/api/v1/intel/developments/{first}/undo").json()
    assert (
        undone["source_count"] == 1
        and client.get(f"/api/v1/intel/developments/{second}").json()["id"] == second
    )
    assert client.post(f"/api/v1/intel/developments/{first}/undo").status_code == 409

    client.post("/api/v1/intel/developments/merge", json={"ids": [first, second]})
    sources = client.get(f"/api/v1/intel/developments/{first}").json()["sources"]
    moving = next(s["item_id"] for s in sources if "vllm.ai" in s["url"])
    after = client.post(f"/api/v1/intel/developments/{first}/split", json={"item_ids": [moving]}).json()
    assert after["source_count"] == 1
    assert client.get("/api/v1/intel/developments").json()["total"] == 2
    every = [s["item_id"] for s in sources]
    assert (
        client.post(f"/api/v1/intel/developments/{first}/split", json={"item_ids": every}).status_code == 422
    )
    assert client.post(f"/api/v1/intel/developments/{first}/undo").json()["source_count"] == 2
    assert client.get("/api/v1/intel/developments").json()["total"] == 1


def test_a_split_item_stays_apart_on_the_next_fetch(conn):
    ingest(conn, "openai-news", item())
    ingest(conn, "hacker-news", post("2", "GPT-7 thread", OFFICIAL))
    (dev,) = developments(conn)
    moving = next(i["id"] for i in group.items_of(conn, dev["id"]) if i["platform"] == "hackernews")
    group.split(conn, dev["id"], [moving])
    conn.commit()
    ingest(conn, "hacker-news", post("2", "GPT-7 thread", OFFICIAL, engagement={"hn_points": 10}))
    assert len(developments(conn)) == 2


def test_unknowns_are_listed_and_nothing_is_invented(conn):
    ingest(conn, "openai-news", item(summary="GPT-7 is 3x faster."))
    claim = conn.execute("SELECT * FROM claims").fetchone()
    unknowns = json.loads(claim["unknowns_json"])
    assert "Hardware is not stated." in unknowns and "The comparison baseline is not stated." in unknowns
    assert claim["scope"] is None and claim["counterevidence"] is None
    assert conn.execute("SELECT count(*) FROM models").fetchone()[0] == 0  # no model row from prose


def test_capability_rows_follow_the_development(conn):
    demo = post("10", "A model reconstructs shredded documents in a video demo", "https://example.org/demo")
    ingest(conn, "hacker-news", demo)
    capability = conn.execute("SELECT * FROM capabilities").fetchone()
    assert capability["category"] == "document_reconstruction" and capability["reproduced"] == "unknown"
    assert capability["evidence"] == "demo_only" and capability["credibility"] == "low"
    assert capability["conditions"] is None and capability["previous_models"] == "unknown"


def test_model_facts_name_their_source_and_hub_beats_listing(client, conn):
    hub = item("Qwen/Qwen9-7B", "https://huggingface.co/Qwen/Qwen9-7B", "Qwen/Qwen9-7B", summary=None,
               platform="huggingface", item_type="model",
               raw={"model_id": "Qwen/Qwen9-7B", "params_total": 7_100_000_000, "license": "apache-2.0",
                    "model_type": "qwen9_moe", "pipeline_tag": "text-generation"})  # fmt: skip
    ingest(conn, "hf-orgs", hub)
    listing = {
        "origin": "openrouter", "listing_id": "qwen/qwen9-7b", "name": "Qwen9 7B", "org": "qwen",
        "url": "https://openrouter.ai/qwen/qwen9-7b", "context_length": 65536, "open_weights": False,
        "input_modalities": ["text"], "output_modalities": ["text"], "parameters": ["tools"],
        "created_at": "2026-12-30T00:00:00Z", "prices": {"input": 0.1, "output": 0.2},
    }  # fmt: skip
    pipeline.ingest(conn, "openrouter-models", Batch(bench_models=[listing]))
    conn.commit()
    (row,) = client.get("/api/v1/intel/models").json()["items"]
    detail = client.get(f"/api/v1/intel/models/{row['id']}").json()
    assert detail["developer"] == "Qwen (Alibaba)" and detail["open_weights"] is True
    assert detail["params_total_b"]["value"] == 7.1
    assert detail["params_total_b"]["source_name"] == "Hugging Face model hub"
    assert detail["context_input"]["source_name"] == "OpenRouter listing"
    assert detail["release"]["source_name"] == "Hugging Face model hub"
    assert detail["architecture_fact"]["value"] == "MoE" and detail["params_active_b"]["value"] is None
    assert detail["params_active_b"]["source_url"] is None and detail["speed"]["tps"]["value"] is None

    refused = client.patch(f"/api/v1/intel/models/{row['id']}", json={"params_active_b": 1.2})
    assert refused.status_code == 422
    fixed = client.patch(
        f"/api/v1/intel/models/{row['id']}",
        json={"params_total_b": 7.0, "source_url": "https://example.org/card"},
    ).json()
    assert fixed["params_total_b"]["value"] == 7.0 and "example.org" in fixed["params_total_b"]["source_name"]
    ingest(conn, "hf-orgs", Item(**{**hub.__dict__, "engagement": {"hf_likes": 5}}))
    assert client.get(f"/api/v1/intel/models/{row['id']}").json()["params_total_b"]["value"] == 7.0


def price(value, days_ago=0, **kwargs):
    return {
        "model_name": "Model 9", "provider": "Somewhere", "kind": "input", "price": value,
        "unit": "per_1m_tokens", "gpu": None, "observed_at": f"2026-12-{31 - days_ago:02d}T00:00:00Z",
        "source_url": "https://example.org/p", "source_name": "Test", **kwargs,
    }  # fmt: skip


def test_prices_are_appended_only_on_change_and_drops_alert_for_used_models(client, conn):
    client.patch("/api/v1/settings", json={"used_models": ["Model 9"]})
    assert catalog.record_price(conn, price(2.0, 10)) is True
    assert catalog.record_price(conn, price(2.0, 5)) is False
    assert catalog.record_price(conn, price(1.0, 1)) is True
    assert catalog.record_price(conn, price(0, 0)) is False
    conn.commit()
    changes = client.get("/api/v1/intel/prices/changes?days=30").json()["items"]
    assert [(c["old_price"], c["new_price"], c["change_pct"]) for c in changes] == [(2.0, 1.0, -50.0)]
    history = client.get("/api/v1/intel/prices/history?model=Model 9").json()["items"]
    assert [p["price"] for p in history] == [2.0, 1.0]
    current = client.get("/api/v1/intel/prices").json()["items"]
    assert [p["price"] for p in current] == [1.0]
    alerts = client.get("/api/v1/alerts").json()["items"]
    assert [a["kind"] for a in alerts] == ["price_drop"] and "50%" in alerts[0]["title"]


def test_maintenance_states():
    assert catalog.maintenance("2026-12-20T00:00:00Z", False) == "active"
    assert catalog.maintenance("2026-09-01T00:00:00Z", False) == "slowing"
    assert catalog.maintenance("2025-01-01T00:00:00Z", False) == "stale"
    assert catalog.maintenance("2026-12-20T00:00:00Z", True) == "archived"
    assert catalog.maintenance(None, False) == "unknown"


def test_trend_needs_data_and_hype_needs_evidence():
    assert technologies.trend([0] * 8 + [3, 3, 3, 3]) == "insufficient_data"  # nothing older than 4 weeks
    assert technologies.trend([0, 0, 0, 0, 1, 1, 1, 1, 3, 3, 3, 3]) == "rising"
    assert technologies.trend([0, 0, 0, 0, 3, 3, 3, 3, 1, 1, 1, 1]) == "declining"
    assert technologies.trend([0, 0, 0, 0, 2, 2, 2, 2, 2, 2, 2, 2]) == "steady"
    assert technologies.evidence_vs_hype(0, 0, 1)[0] == "unknown"
    assert technologies.evidence_vs_hype(4, 0, 6)[0] == "supported"
    assert technologies.evidence_vs_hype(0, 0, 9)[0] == "unsupported"
    assert technologies.evidence_vs_hype(1, 0, 9)[0] == "mixed"


def test_arxiv_keeps_only_relevant_papers(conn):
    settings = Context(conn).settings
    wanted = item("1", "https://arxiv.org/abs/2612.00002", "Speculative decoding for KV cache reuse",
                  summary="Inference serving with a draft model.", item_type="paper")  # fmt: skip
    other = item("2", "https://arxiv.org/abs/2612.00003", "A survey of medieval poetry",
                 summary="Rhyme schemes.", item_type="paper")  # fmt: skip
    assert pipeline.select_papers([other, wanted], settings, 10) == [wanted]
    assert pipeline.select_papers([wanted], settings, 0) == []


def test_manual_links(client, conn, monkeypatch):
    refused = client.post("/api/v1/intel/manual", json={"url": "https://www.instagram.com/p/x/"})
    assert refused.status_code == 422 and "Instagram" in refused.json()["message"]
    assert client.post("/api/v1/intel/manual", json={"url": "http://example.org/a"}).status_code == 422
    called = []
    monkeypatch.setattr(
        net, "fetch", lambda *a, **k: called.append(a) or (_ for _ in ()).throw(net.Offline("off"))
    )
    saved = client.post("/api/v1/intel/manual", json={"url": "https://x.com/a/status/1", "note": "look"})
    assert saved.status_code == 201 and called == []  # X pages are never fetched
    body = saved.json()
    assert body["primary_source"] == "Added by you" and body["notes"][0]["body"] == "look"
    assert body["evidence"] == "unverified"
    again = client.post("/api/v1/intel/manual", json={"url": "https://x.com/a/status/1"})
    assert again.json()["id"] == body["id"] and again.json()["source_count"] == 1


def test_a_failing_source_keeps_old_data_and_others_still_run(conn, monkeypatch):
    feed = (FIXTURES / "rss_openai.xml").read_bytes()
    monkeypatch.setenv("RICHARD_OFFLINE", "0")
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-25T06:00:00Z")

    def answer(request):
        if request.url.host == "openai.com":
            return httpx.Response(200, content=feed, headers={"content-type": "text/xml"})
        return httpx.Response(429, headers={"retry-after": "7200"})

    monkeypatch.setattr(net, "_transport", httpx.MockTransport(answer))
    pipeline.refresh_source(conn, "openai-news")
    stored = conn.execute("SELECT count(*) FROM items").fetchone()[0]
    assert stored > 0
    conn.execute("UPDATE sources SET enabled=0 WHERE id NOT IN ('openai-news', 'deepmind-blog')")
    conn.execute("UPDATE sources SET last_attempt_at=NULL")
    conn.commit()
    tasks.register_handlers()
    job_id = jobs.enqueue(conn, "refresh_all")
    conn.commit()
    jobs.run_pending()
    result = json.loads(conn.execute("SELECT result_json FROM jobs WHERE id=?", (job_id,)).fetchone()[0])
    assert result == {"refreshed": ["openai-news"], "failed": {"deepmind-blog": "rate_limited"}}
    bad = conn.execute("SELECT * FROM sources WHERE id='deepmind-blog'").fetchone()
    assert bad["last_error_code"] == "rate_limited" and bad["next_attempt_at"] >= "2026-12-25T08:00:00Z"
    assert conn.execute("SELECT count(*) FROM items").fetchone()[0] == stored

    single = jobs.enqueue(
        conn, "refresh_source", {"source_id": "deepmind-blog"}, dedupe_key="source:deepmind-blog"
    )
    conn.commit()
    jobs.run_pending()
    assert jobs.get(conn, single)["state"] == "retryable"


def test_offline_refresh_fails_truthfully(client, conn):
    response = client.post("/api/v1/sources/openai-news/refresh")
    assert response.status_code == 202
    again = client.post("/api/v1/sources/openai-news/refresh")
    assert again.json()["job_id"] == response.json()["job_id"]  # a double click is one job
    tasks.register_handlers()
    jobs.run_pending()
    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    assert job["state"] == "failed" and job["error"]["code"] == "offline"
    source = next(s for s in client.get("/api/v1/sources").json()["items"] if s["id"] == "openai-news")
    assert source["state"] == "failing" and source["last_success_at"] is None
    assert source["reason"] == "Richard is in offline mode, so nothing was fetched."


def test_a_stale_source_says_how_long_it_has_been(client, conn):
    conn.execute("UPDATE sources SET last_success_at='2026-12-29T06:30:00Z' WHERE id='openai-news'")
    conn.commit()
    sources = {s["id"]: s for s in client.get("/api/v1/sources").json()["items"]}
    assert sources["openai-news"]["state"] == "stale"
    assert sources["openai-news"]["reason"] == (
        "No successful refresh for 48 hours, so its items may be out of date."
    )
    assert sources["deepmind-blog"]["state"] == "never_run" and sources["deepmind-blog"]["reason"] is None


def test_scheduler_enqueues_each_due_source_once(conn, monkeypatch):
    assert tasks.schedule(conn) == 0  # offline: nothing to do
    monkeypatch.setenv("RICHARD_OFFLINE", "0")
    first = tasks.schedule(conn)
    assert first > 20
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2027-01-07T06:30:00Z")  # asleep for a week
    assert tasks.schedule(conn) == first
    queued = conn.execute("SELECT count(*) FROM jobs WHERE kind='refresh_source'").fetchone()[0]
    assert queued == first  # one catch-up per source, not a burst of missed runs
    ids = {
        json.loads(r[0])["source_id"]
        for r in conn.execute("SELECT payload_json FROM jobs WHERE kind='refresh_source'")
    }
    assert not ids & {"x", "reddit", "openreview", "manual", "youtube-yannic-kilcher"}


def test_hidden_and_muted_developments_leave_the_lists(client, conn):
    ingest(conn, "openai-news", item())
    ingest(conn, "vllm-blog", item("2", "https://vllm.ai/blog/serving", "Serving notes for large models"))
    assert client.get("/api/v1/intel/developments").json()["total"] == 2
    client.patch("/api/v1/sources/vllm-blog", json={"muted": True})
    assert client.get("/api/v1/intel/developments").json()["total"] == 1
    (only,) = client.get("/api/v1/intel/developments").json()["items"]
    client.post("/api/v1/marks", json={"entity_type": "development", "entity_id": only["id"], "hidden": True})
    assert client.get("/api/v1/intel/developments").json()["total"] == 0
    assert client.get("/api/v1/intel/developments?include_hidden=1").json()["total"] == 2


def test_extract_report_of_an_empty_abstract():
    assert entities.extract_report(None) == {
        "what_changed": None, "main_finding": None, "evidence": None, "limitations": None,
        "significance": None, "method": None,
    }  # fmt: skip
    with db.connect("owner") as other:
        refresh(other, "dev_missing", Context(other))


def release(tag, hour, note):
    return item(
        f"ggml-org/llama.cpp@{tag}", f"https://github.com/ggml-org/llama.cpp/releases/tag/{tag}",
        f"llama.cpp {tag} released", summary=note, platform="github", item_type="release",
        published_at=f"2026-12-30T{hour:02d}:00:00Z",
        raw={"repo": "ggml-org/llama.cpp", "tag": tag, "highlights": [note]},
    )  # fmt: skip


def test_a_days_worth_of_builds_is_one_development(conn):
    ingest(
        conn,
        "github-release-llama-cpp",
        release("b1", 3, "New CUDA kernel"),
        release("b2", 9, "KV cache fix"),
    )
    (dev,) = developments(conn)
    assert dev["title"] == "llama.cpp: 2 releases in a day, latest b2" and dev["kind"] == "inference"
    assert "New CUDA kernel" in dev["summary"] and "KV cache fix" in dev["summary"]
    assert dev["evidence"] == "author_report"


def test_a_hosted_model_is_credited_to_its_publisher_not_the_host(conn):
    hub = item("someone/tiny-9b", "https://huggingface.co/someone/tiny-9b", "someone/tiny-9b", summary=None,
               author="someone", platform="huggingface", item_type="model",
               raw={"model_id": "someone/tiny-9b"})  # fmt: skip
    ingest(conn, "hf-trending", hub)
    (dev,) = developments(conn)
    assert json.loads(dev["companies_json"]) == []
    assert conn.execute("SELECT count(*) FROM alerts").fetchone()[0] == 0


def test_a_question_on_a_forum_is_a_discussion(conn):
    ingest(conn, "hacker-news", post("12", "Ask HN: will jailbreaking cheap LLMs bloom?"))
    (dev,) = developments(conn)
    assert dev["kind"] == "social" and conn.execute("SELECT count(*) FROM capabilities").fetchone()[0] == 0


def test_one_source_cannot_fill_today(client, conn):
    for number in range(6):
        ingest(conn, "vllm-blog", item(str(number), f"https://vllm.ai/blog/{number}", f"vLLM serving note {number}",
                                       published_at="2026-12-31T01:00:00Z"))  # fmt: skip
    ingest(conn, "openai-news", item("x", OFFICIAL, "Introducing GPT-7"))
    top = client.get("/api/v1/home").json()["today"]["top"]
    assert "Introducing GPT-7" in [d["title"] for d in top[:3]] and len(top) == 7


def test_a_chosen_kind_survives_later_fetches(client, conn):
    body = {"url": "https://vllm.ai/blog/serving", "title": "Serving notes", "kind": "benchmark"}
    saved = client.post("/api/v1/intel/manual", json=body).json()
    assert saved["kind"] == "benchmark"
    ingest(conn, "vllm-blog", item("9", body["url"], "vLLM serving notes"))
    after = client.get(f"/api/v1/intel/developments/{saved['id']}").json()
    assert after["kind"] == "benchmark" and after["title"] == "vLLM serving notes"


def test_relevance_order_follows_what_was_just_recorded(client, conn):
    ingest(conn, "openai-news", item("1", OFFICIAL, "Introducing GPT-7"))
    ingest(conn, "vllm-blog", item("2", "https://vllm.ai/blog/a", "A note about Zephyrine pipelines",
                                   summary="Zephyrine pipelines explained."))  # fmt: skip
    client.patch("/api/v1/settings", json={"used_models": ["Zephyrine"]})
    ordered = client.get("/api/v1/intel/developments?sort=relevance").json()["items"]
    assert ordered[0]["title"] == "A note about Zephyrine pipelines"
    assert ordered[0]["personal_score"] >= ordered[1]["personal_score"]
