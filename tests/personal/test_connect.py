"""What you missed, personalised intelligence and freshness, against rows in B's tables."""

import json

import pytest

from server.personal import connect, home, profile

API = "/api/v1"
NOW = "2026-12-30T00:00:00Z"


def call(client, method, path, status=200, **kwargs):
    response = client.request(method, API + path, **kwargs)
    assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text}"
    return response.json()


def insert(conn, table, **values):
    columns = ", ".join(values)
    conn.execute(f"INSERT INTO {table}({columns}) VALUES ({','.join('?' * len(values))})", [*values.values()])
    conn.commit()


def development(conn, dev_id, title, kind="inference", concepts=(), at=NOW, **extra):
    values = {
        "id": dev_id,
        "kind": kind,
        "title": title,
        "primary_url": f"https://example.com/{dev_id}",
        "first_seen_at": at,
        "last_updated_at": at,
        "event_at": at,
        "concepts_json": json.dumps(list(concepts)),
        "global_score": 50,
        "personal_score": 20,
        **extra,
    }
    insert(conn, "developments", **values)


def mark(client, dev_id, **flags):
    call(client, "POST", "/marks", json={"entity_type": "development", "entity_id": dev_id, **flags})


def log(client, title, kind="built", **body):
    return call(client, "POST", "/activities", 201, json={"kind": kind, "title": title, **body})


def statuses(client, period="week"):
    found = call(client, "GET", "/connect/missed", params={"period": period})
    return {m["development"]["id"]: (m["your_status"], m["reason"]) for m in found}


def personalised(client):
    found = call(client, "GET", "/connect/personalised")
    return {(p["development"]["id"], p["kind"]): p for p in found}


def test_empty_workspace_has_nothing_to_report(client):
    for path in ("/connect/missed", "/connect/personalised", "/connect/freshness"):
        assert call(client, "GET", path) == []


def test_every_missed_status(client, conn):
    development(conn, "dev_explored", "A", concepts=["jepa"])
    development(conn, "dev_researched", "B", concepts=["kv-cache"], at="2026-12-28T00:00:00Z")
    development(conn, "dev_seen", "C", concepts=["world-models"])
    development(conn, "dev_price", "Nimbus 32B price cut", kind="pricing")
    development(conn, "dev_partial", "D", concepts=["cuda"])
    development(conn, "dev_new", "E", concepts=["robotics"])
    development(conn, "dev_hidden", "F")
    development(conn, "dev_old", "G", at="2026-12-10T00:00:00Z")
    call(client, "PATCH", "/settings", json={"used_models": ["Nimbus 32B"]})
    log(client, "CUDA work", concepts=["cuda"], day="2026-12-01")
    log(client, "Read on caching", kind="studied", concepts=["kv-cache"])
    mark(client, "dev_explored", explored=True)
    mark(client, "dev_seen", seen=True)
    mark(client, "dev_hidden", hidden=True)
    shown = statuses(client)
    assert {key: value[0] for key, value in shown.items()} == {
        "dev_explored": "already_explored",
        "dev_researched": "already_researched",
        "dev_seen": "aware_not_investigated",
        "dev_price": "missed",
        "dev_partial": "partially_explored",
        "dev_new": "unexplored",
    }
    assert "a model you use (Nimbus 32B)" in shown["dev_price"][1]
    assert "no notes or activity" in shown["dev_seen"][1]
    assert "KV cache" in shown["dev_researched"][1]
    assert "dev_old" in statuses(client, "month")
    labels = {m["status_label"] for m in call(client, "GET", "/connect/missed")}
    assert "Aware, haven't investigated" in labels


def test_research_before_a_development_appeared_does_not_count(client, conn):
    log(client, "Read on caching", kind="studied", concepts=["kv-cache"], day="2026-12-01")
    development(conn, "dev_1", "New cache layout", concepts=["kv-cache"])
    assert statuses(client)["dev_1"][0] == "partially_explored"


def setup_owner(client):
    call(
        client,
        "PATCH",
        "/settings",
        json={"used_models": ["Nimbus 32B"], "startup": {"name": "Acme", "focus": ["edge serving"]}},
    )
    project = call(
        client,
        "POST",
        "/projects",
        201,
        json={"name": "Gateway", "technologies": ["SGLang"], "repos": ["pk/gateway"]},
    )
    run = call(
        client,
        "POST",
        "/experiments",
        201,
        json={
            "title": "AWQ run",
            "model_name": "Nimbus 32B",
            "gpu": "H100",
            "engine": "vLLM",
            "quantisation": "AWQ",
            "run_at": "2026-12-01",
        },
    )
    return project["id"], run["id"]


def test_personalised_rules_and_their_links(client, conn):
    project_id, run_id = setup_owner(client)
    log(client, "OOM with paged attention", kind="problem", concepts=["paged-attention"])
    development(conn, "dev_project", "SGLang adds a feature")
    development(
        conn, "dev_repo", "New release", kind="repo", primary_url="https://github.com/pk/gateway/releases"
    )
    development(conn, "dev_engine", "vLLM 2.0 ships")
    development(conn, "dev_problem", "Better block allocator", concepts=["paged-attention"], kind="paper")
    development(conn, "dev_tested", "A faster AWQ kernel", kind="paper")
    development(conn, "dev_startup", "Funding for edge serving firms", kind="industry")
    development(
        conn, "dev_outside", "A robotics result", kind="capability", global_score=90, personal_score=5
    )
    development(conn, "dev_quiet", "Nothing related", kind="other")
    shown = personalised(client)
    assert shown[("dev_project", "affects_project")]["link"]["id"] == project_id
    assert "pk/gateway" in shown[("dev_repo", "affects_project")]["reason"]
    assert shown[("dev_engine", "better_infrastructure")]["link"]["id"] == run_id
    assert shown[("dev_problem", "related_problem")]["link"]["type"] == "activity"
    assert shown[("dev_tested", "relevant_to_experiment")]["link"]["id"] == run_id
    assert "Acme" in shown[("dev_startup", "affects_startup")]["reason"]
    assert ("dev_outside", "outside_interests") in shown
    assert not any(dev == "dev_quiet" for dev, _ in shown)
    detail = call(client, "GET", f"/projects/{project_id}")
    assert {a["development"]["id"] for a in detail["affecting"]} == {"dev_project", "dev_repo"}


def test_answers_an_unanswered_question(client, conn):
    body = {"text": "You said:\nHow large is the Nimbus prefix cache overhead?\nChatGPT said:\nI don't know."}
    shown = call(client, "POST", "/imports/preview", json=body)
    choices = [{"temp_id": c["temp_id"]} for c in shown["conversations"]]
    call(
        client, "POST", "/imports/confirm", json={"preview_id": shown["preview_id"], "conversations": choices}
    )
    development(conn, "dev_1", "Measured prefix cache overhead in Nimbus", concepts=["prefix-caching"])
    hit = personalised(client)[("dev_1", "answers_question")]
    assert hit["reason"].startswith("May answer") and hit["link"]["type"] == "conversation"


def price(conn, row_id, amount, at, model="Nimbus 32B", provider="Sample Cloud", kind="input", gpu=None):
    insert(
        conn,
        "prices",
        id=row_id,
        model_name=model,
        provider=provider,
        kind=kind,
        price=amount,
        unit="per_1m_tokens",
        gpu=gpu,
        observed_at=at,
        source_url="https://example.com/price",
        source_name="Example",
    )


def test_cheaper_api_needs_a_sourced_lower_price(client, conn):
    setup_owner(client)
    development(conn, "dev_price", "Nimbus 32B is cheaper", kind="pricing")
    price(conn, "p1", 1.0, "2026-12-01T00:00:00Z")
    assert ("dev_price", "cheaper_api") not in personalised(client)
    price(conn, "p2", 0.6, "2026-12-29T00:00:00Z")
    hit = personalised(client)[("dev_price", "cheaper_api")]
    assert "from $1 to $0.6" in hit["reason"]
    fresh = call(client, "GET", "/connect/freshness")
    assert [f["kind"] for f in fresh] == ["price_dropped"] and fresh[0]["your_context"][
        "type"
    ] == "experiment"


def model(conn, model_id, name, date, previous=None, categories=("coding",)):
    insert(
        conn,
        "models",
        id=model_id,
        key=model_id,
        name=name,
        release_date=date,
        previous_model_id=previous,
        categories_json=json.dumps(list(categories)),
        first_seen_at=f"{date}T00:00:00Z",
        updated_at=f"{date}T00:00:00Z",
    )


def score(conn, row_id, model_id, value):
    insert(
        conn,
        "benchmark_results",
        id=row_id,
        benchmark_id="bench_test",
        model_id=model_id,
        score=value,
        unit="%",
        reported_by="independent",
        source_url="https://example.com/s",
        source_name="Example",
        retrieved_at=NOW,
        created_at=NOW,
    )


def test_replacement_needs_a_newer_model_with_a_sourced_better_result(client, conn):
    setup_owner(client)
    insert(conn, "benchmarks", id="bench_test", name="Test bench", category="coding", unit="%")
    model(conn, "mdl_old", "Nimbus 32B", "2026-06-01")
    model(conn, "mdl_new", "Cirrus 30B", "2026-12-20")
    development(conn, "dev_model", "Cirrus 30B released", kind="model_release", models_json='["mdl_new"]')
    assert ("dev_model", "replacement_model") not in personalised(client)  # nothing sourced to compare
    score(conn, "r_old", "mdl_old", 60)
    score(conn, "r_new", "mdl_new", 55)
    assert ("dev_model", "replacement_model") not in personalised(client)  # worse
    conn.execute("UPDATE benchmark_results SET score=72 WHERE id='r_new'")
    conn.commit()
    reason = personalised(client)[("dev_model", "replacement_model")]["reason"]
    assert "72 against 60 on Test bench" in reason


def test_freshness_rules(client, conn):
    project_id, run_id = setup_owner(client)
    log(
        client,
        "Paged attention crashes on long prompts",
        kind="problem",
        concepts=["paged-attention"],
        day="2026-12-01",
    )
    log(client, "Looked at prefix caching", kind="researched", concepts=["prefix-caching"], day="2026-09-15")
    model(conn, "mdl_old", "Nimbus 32B", "2026-06-01")
    model(conn, "mdl_next", "Nimbus 32B v2", "2026-12-20", previous="mdl_old")
    development(conn, "dev_faster", "Prefix caching now 3x faster", concepts=["prefix-caching"])
    development(
        conn,
        "dev_fix",
        "Release fixes paged attention crashes on long prompts",
        concepts=["paged-attention"],
        kind="repo",
    )
    development(conn, "dev_paper", "A saved paper", kind="paper", version=1)
    saved = call(client, "POST", "/resources", 201, json={"kind": "paper", "development_id": "dev_paper"})
    conn.execute(
        "UPDATE developments SET version=2, last_updated_at='2027-01-02T00:00:00Z' WHERE id='dev_paper'"
    )
    insert(
        conn,
        "releases",
        id="rel_1",
        repo_id="pk/gateway",
        tag="v2",
        published_at="2027-01-01T00:00:00Z",
        url="https://github.com/pk/gateway/releases/v2",
    )
    conn.execute("UPDATE projects SET created_at='2026-11-01T00:00:00Z'")
    conn.commit()
    found = {f["kind"]: f for f in call(client, "GET", "/connect/freshness")}
    assert set(found) == {
        "model_updated", "faster_implementation", "limitation_fixed", "paper_superseded", "repo_release",
    }  # fmt: skip
    assert found["model_updated"]["your_context"]["id"] == run_id
    assert found["faster_implementation"]["development"]["id"] == "dev_faster"
    assert "reported" in found["limitation_fixed"]["detail"]
    assert found["paper_superseded"]["your_context"]["id"] == saved["id"]
    assert found["repo_release"]["your_context"]["id"] == project_id


def test_links_for_one_development(client, conn):
    project_id, run_id = setup_owner(client)
    development(conn, "dev_1", "SGLang and vLLM compared for quantisation", concepts=["quantisation", "awq"])
    call(client, "POST", "/resources", 201, json={"kind": "article", "development_id": "dev_1"})
    links = connect.links_for_development(conn, "dev_1")
    by_kind = {}
    for link in links:
        by_kind.setdefault(link["kind"], []).append(link["ref"]["id"])
        assert link["reason"] and link["ref"]["route"].startswith("/")
    assert by_kind["project"] == [project_id] and by_kind["experiment"] == [run_id]
    assert "quantisation" in by_kind["concept"] and by_kind["resource"]
    assert connect.links_for_development(conn, "dev_missing") == []
    assert call(client, "GET", "/intel/developments/dev_1")["personal_links"]


def test_interest_profile(client, conn):
    setup_owner(client)
    log(client, "OOM in the KV cache", kind="problem", concepts=["kv-cache"])
    conn.execute("UPDATE companies SET watched=1 WHERE id IN (SELECT id FROM companies LIMIT 1)")
    conn.commit()
    shown = profile.interest_profile(conn)
    assert set(shown) == {
        "concept_weights", "followed_topics", "project_technologies", "experiment_models",
        "experiment_engines", "experiment_gpus", "used_models", "used_providers", "open_question_concepts",
        "problem_concepts", "watched_companies",
    }  # fmt: skip
    assert shown["project_technologies"] == ["SGLang"] and shown["experiment_gpus"] == ["H100"]
    assert shown["problem_concepts"] == ["kv-cache"] and shown["watched_companies"]
    assert all(0 < w <= 1 for w in shown["concept_weights"].values())
    assert shown["concept_weights"]["vllm"] > shown["concept_weights"]["kv-cache"]


def test_home_personal(client, conn):
    setup_owner(client)
    development(conn, "dev_1", "SGLang adds a feature")
    log(client, "Router", day="2026-12-30", concepts=["cuda"])
    conn.commit()
    shown = home.home_personal(conn, now=None, day="2026-12-31", previous_visit_at=None)
    assert set(shown) == {"relevant", "recent_activity", "progress", "missed", "project_changes", "freshness"}
    assert len(shown["recent_activity"]["heatmap"]) == 14
    assert shown["progress"]["concepts_moved_up"] > 0
    assert shown["progress"]["observation"].startswith("In the last 14 days you recorded 1 activity on 1 day")
    assert shown["project_changes"][0]["development"]["id"] == "dev_1"
    assert shown["missed"][0]["your_status"] == "missed"
    body = call(client, "GET", "/home")
    assert body["progress"]["window_days"] == 14 and body["relevant"]


@pytest.mark.parametrize("period", ["week", "month"])
def test_briefing_uses_the_personal_half(client, period):
    log(client, "Router")
    body = call(client, "GET", "/briefing", params={"period": period})
    assert body["personal"]["history"]["totals"]["count"] == 1
    assert body["personal"]["progress"]["window_days"] >= 1


def test_delete_scopes_report_counts_and_recompute(client, conn):
    setup_owner(client)
    development(conn, "dev_1", "JEPA note", kind="paper", concepts=["jepa"])
    mark(client, "dev_1", explored=True)
    log(client, "Kernel", concepts=["cuda"])
    call(client, "PATCH", "/knowledge/concepts/softmax", json={"owner_status": "verified"})

    def status(slug):
        return call(client, "GET", f"/knowledge/concepts/{slug}")["status"]

    removed = call(client, "POST", "/delete", json={"scope": "experiments", "confirm": "DELETE"})
    assert removed["affected"]["experiments"] == 1
    assert status("awq") == "unexplored" and status("cuda") == "implemented"  # other work stays
    removed = call(client, "POST", "/delete", json={"scope": "activities", "confirm": "DELETE"})
    assert removed["affected"]["activities"] >= 1
    assert status("cuda") == "unexplored" and status("softmax") == "verified"
    call(client, "POST", "/delete", json={"scope": "knowledge", "confirm": "DELETE"})
    assert status("softmax") == "unexplored" and status("jepa") == "explored"  # the mark is still there
    call(client, "POST", "/delete", json={"scope": "all", "confirm": "DELETE"})
    assert status("jepa") == "unexplored"
    assert call(client, "GET", "/projects")["total"] == 0
    assert call(client, "GET", "/search", params={"q": "speculative"})[
        "items"
    ]  # concepts are searchable again


def test_restore_keeps_personal_records(client):
    setup_owner(client)
    log(client, "Kernel", concepts=["cuda"])
    archive = call(client, "POST", "/export", json={"passphrase": "not-a-real-passphrase"})
    call(client, "POST", "/delete", json={"scope": "personal", "confirm": "DELETE"})
    assert call(client, "GET", "/experiments")["total"] == 0
    body = {"archive": archive, "passphrase": "not-a-real-passphrase", "confirm": "RESTORE"}
    call(client, "POST", "/restore", json=body)
    assert call(client, "GET", "/experiments")["total"] == 1
    assert call(client, "GET", "/knowledge/concepts/cuda")["status"] == "implemented"


def test_one_record_cannot_flood_and_updates_are_not_repeated(client, conn):
    setup_owner(client)
    call(
        client,
        "POST",
        "/experiments",
        201,
        json={
            "title": "Second AWQ run",
            "model_name": "Nimbus 32B",
            "gpu": "H100",
            "engine": "vLLM",
            "run_at": "2026-12-05",
        },
    )
    for number in range(6):
        development(conn, f"dev_{number}", f"Study {number}: an AWQ result", kind="paper")
    hits = [key for key in personalised(client) if key[1] == "relevant_to_experiment"]
    assert len(hits) == 3
    model(conn, "mdl_old", "Nimbus 32B", "2026-06-01")
    model(conn, "mdl_next", "Nimbus 32B v2", "2026-12-20", previous="mdl_old")
    updates = [f for f in call(client, "GET", "/connect/freshness") if f["kind"] == "model_updated"]
    assert len(updates) == 1 and updates[0]["your_context"]["title"] == "Second AWQ run"


@pytest.mark.parametrize(
    ("title", "evidence", "claimed"),
    [
        ("Prefix caching now 3x faster", "author_report", True),
        ("Prefix caching does not improve throughput, and is not faster", "author_report", False),
        ("Prefix caching now 3x faster", "rumour", False),
        ("Prefix caching now 3x faster", "disputed", False),
    ],
)
def test_faster_needs_an_undisputed_positive_claim(client, conn, title, evidence, claimed):
    log(client, "Looked at prefix caching", kind="researched", concepts=["prefix-caching"], day="2026-09-15")
    development(conn, "dev_1", title, concepts=["prefix-caching"], evidence=evidence)
    found = [f["kind"] for f in call(client, "GET", "/connect/freshness")]
    assert ("faster_implementation" in found) is claimed


def test_one_passing_tag_is_not_already_researched(client, conn):
    development(
        conn,
        "dev_1",
        "A cache fix",
        concepts=["kv-cache", "prefix-caching", "paged-attention"],
        at="2026-12-28T00:00:00Z",
    )
    log(client, "Skimmed", kind="studied", concepts=["kv-cache"])
    assert statuses(client)["dev_1"][0] == "partially_explored"


def test_each_subject_appears_once_in_freshness(client, conn):
    setup_owner(client)
    for row_id, kind, old, new in (("in", "input", 0.6, 0.36), ("out", "output", 2.4, 1.44)):
        price(conn, f"{row_id}1", old, "2026-12-01T00:00:00Z", kind=kind)
        price(conn, f"{row_id}2", new, "2026-12-29T00:00:00Z", kind=kind)
    model(conn, "mdl_old", "Nimbus 32B", "2026-06-01")
    model(conn, "mdl_a", "Nimbus 32B v2", "2026-12-20", previous="mdl_old")
    model(conn, "mdl_b", "Nimbus 32B V2", "2026-12-21", previous="mdl_old")  # listed twice by sources
    log(client, "Looked at prefix caching", kind="researched", concepts=["prefix-caching"], day="2026-09-15")
    for number in (1, 2, 3):
        development(
            conn,
            f"dev_fast{number}",
            f"Prefix caching {number}x faster",
            concepts=["prefix-caching"],
            at=f"2026-12-{20 + number}T00:00:00Z",
        )
    for number in (1, 2):
        log(
            client,
            "Paged attention crashes on long prompts",
            kind="problem",
            concepts=["paged-attention"],
            day="2026-12-01",
        )
        development(
            conn,
            f"dev_fix{number}",
            "Release fixes paged attention crashes on long prompts",
            concepts=["paged-attention"],
            kind="repo",
            at=f"2026-12-{27 + number}T00:00:00Z",
        )
    found = call(client, "GET", "/connect/freshness")
    kinds = sorted(f["kind"] for f in found)
    assert kinds == ["faster_implementation", "limitation_fixed", "model_updated", "price_dropped"]
    by_kind = {f["kind"]: f for f in found}
    detail = by_kind["price_dropped"]["detail"]
    assert "input from $0.6 to $0.36 and output from $2.4 to $1.44" in detail
    assert by_kind["faster_implementation"]["development"]["id"] == "dev_fast3"
    assert "2 more reports" in by_kind["faster_implementation"]["detail"]
    assert by_kind["limitation_fixed"]["development"]["id"] == "dev_fix2"
    assert "1 more report." in by_kind["limitation_fixed"]["detail"]


def test_development_summaries_keep_the_sentiment(client, conn):
    development(conn, "dev_1", "Users report a regression", kind="social", sentiment="negative")
    development(conn, "dev_2", "A new kernel")
    items = call(client, "GET", "/intel/developments")["items"]
    assert {i["id"]: i["sentiment"] for i in items} == {"dev_1": "negative", "dev_2": "unknown"}


def observation(client):
    return call(client, "GET", "/home")["progress"]["observation"]


def test_progress_says_which_levels_the_moved_concepts_reached(client, conn):
    log(client, "Read on caching", kind="studied", concepts=["kv-cache"])
    one = "In the last 14 days you recorded 1 activity on 1 day, and 1 concept moved up a level, to explored."
    assert observation(client) == one
    development(conn, "dev_1", "Two architectures", concepts=["jepa", "world-models"])
    mark(client, "dev_1", seen=True)  # only seen: encountered
    log(client, "Kernel work", concepts=["cuda"])  # built: implemented
    assert observation(client) == (
        "In the last 14 days you recorded 2 activities on 1 day, and 4 concepts moved up a level: "
        "2 to encountered, 1 to explored, 1 to implemented."
    )
    assert call(client, "GET", "/home")["progress"]["concepts_moved_up"] == 4
    briefing = call(client, "GET", "/briefing", params={"period": "day"})["personal"]["progress"]
    assert briefing["observation"].startswith("In the last day you recorded 2 activities on 1 day")
    assert briefing["observation"].endswith("2 to encountered, 1 to explored, 1 to implemented.")


def test_progress_with_nothing_moved_names_no_level(client):
    log(client, "Admin", concepts=[])
    assert observation(client) == (
        "In the last 14 days you recorded 1 activity on 1 day, and 0 concepts moved up a level."
    )
