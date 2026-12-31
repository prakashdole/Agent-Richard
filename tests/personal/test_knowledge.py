"""Status projection (pure) and the knowledge endpoints."""

import pytest

from server.personal import knowledge

API = "/api/v1"
LATER = "2026-12-02T00:00:00Z"


def row(strength, kind, at="2026-12-01T00:00:00Z", source="s1"):
    return {"strength": strength, "kind": kind, "at": at, "source_type": "conversation", "source_id": source}


@pytest.mark.parametrize(
    ("rows", "status"),
    [
        ([], "unexplored"),
        ([row("inferred", "ai_mention")], "encountered"),
        ([row("inferred", "saved")], "encountered"),
        ([row("inferred", "seen_development")], "encountered"),
        ([row("inferred", "discussed")], "explored"),
        ([row("inferred", "used_in_own_words")], "explored"),
        ([row("inferred", "discussed", source=str(i)) for i in range(50)], "explored"),
        ([row("self_reported", "self_report")], "understood"),
        ([row("demonstrated", "applied")], "applied"),
        ([row("demonstrated", "implemented")], "implemented"),
        ([row("demonstrated", "verified"), row("demonstrated", "applied")], "verified"),
        ([row("demonstrated", "wrote_it_up")], "applied"),
        ([row("inferred", "discussed"), row("inferred", "struggle", LATER)], "needs_attention"),
        # Positive evidence after the confusion clears the flag; another mention does not.
        ([row("inferred", "struggle"), row("demonstrated", "applied", LATER)], "applied"),
        ([row("inferred", "struggle"), row("inferred", "insight", LATER)], "explored"),
        ([row("inferred", "struggle"), row("inferred", "discussed", LATER)], "needs_attention"),
        # One unresolved question is normal; repeated ones are not.
        ([row("inferred", "repeated_question")], "explored"),
        ([row("inferred", "repeated_question"), row("inferred", "unanswered_question")], "needs_attention"),
        ([row("self_reported", "self_reported_confusion")], "needs_attention"),
    ],
)
def test_projection(rows, status):
    assert knowledge.project(rows)["status"] == status


def test_owner_override_wins_and_is_explained():
    state = knowledge.project([row("demonstrated", "implemented")], "encountered")
    assert (state["status"], state["status_source"]) == ("encountered", "owner")
    assert "overrides" in state["status_explanation"][-1]
    assert state["demonstrated"] == 1  # the evidence stays


def test_explanation_and_counts():
    rows = [row("inferred", "discussed"), row("inferred", "asked"), row("inferred", "struggle", source="s2")]
    state = knowledge.project(rows)
    assert state["mentions"] == 2 and state["questions"] == 1 and state["confusions"] == 1
    assert len(state["status_explanation"]) == 2
    assert "not proof" in state["status_explanation"][0]
    assert knowledge.project([])["status_explanation"] == ["No record of this concept yet → unexplored."]


def get(client, path, **params):
    response = client.get(API + path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_domains_and_concept_list(client):
    domains = get(client, "/knowledge/domains")
    assert len(domains) == 14
    inference = next(d for d in domains if d["id"] == "inference")
    assert inference["by_status"]["unexplored"] == inference["concept_count"] > 20
    listed = get(client, "/knowledge/concepts", domain="mathematics", limit=200)
    assert listed["total"] == len(listed["items"]) > 25
    assert get(client, "/knowledge/concepts", q="moe")["items"][0]["slug"] == "mixture-of-experts"
    chain = get(client, "/knowledge/concepts", q="chain rule")["items"][0]
    assert chain["prerequisite_slugs"] == ["derivatives"]
    selected = get(client, "/knowledge/concepts", curriculum=1, limit=200)
    assert all(c["in_curriculum"] for c in selected["items"]) and selected["total"] > 50
    everything = get(client, "/knowledge/concepts", limit=500)
    assert len(everything["items"]) == everything["total"] > 200 and everything["next_cursor"] is None
    first = get(client, "/knowledge/concepts", limit=10)
    second = get(client, "/knowledge/concepts", limit=10, cursor=first["next_cursor"])
    assert first["items"][0]["slug"] != second["items"][0]["slug"]


def test_self_report_override_and_curriculum(client):
    path = f"{API}/knowledge/concepts/softmax"
    report = {"self_report": {"understood": True, "note": "did it by hand"}}
    understood = client.patch(path, json=report).json()
    assert understood["status"] == "understood" and understood["evidence_counts"]["self_reported"] == 1
    assert "self-reported" in " ".join(understood["status_explanation"])
    owned = client.patch(path, json={"owner_status": "verified"}).json()
    assert (owned["status"], owned["status_source"]) == ("verified", "owner")
    cleared = client.patch(path, json={"owner_status": None}).json()
    assert (cleared["status"], cleared["status_source"]) == ("understood", "derived")
    confused = client.patch(path, json={"self_report": {"understood": False}}).json()
    assert confused["status"] == "needs_attention"
    assert client.patch(path, json={"in_curriculum": False}).json()["in_curriculum"] is False
    detail = get(client, "/knowledge/concepts/speculative-decoding")
    assert "speculative-acceptance-algorithm" in [c["slug"] for c in detail["children"]]
    assert "decode-phase" in [c["slug"] for c in detail["prerequisites"]]


def test_curriculum_follows_the_settings_list_when_set(client):
    client.patch(f"{API}/settings", json={"curriculum": ["vectors"]})
    assert [c["slug"] for c in get(client, "/knowledge/concepts", curriculum=1)["items"]] == ["vectors"]
    client.patch(f"{API}/knowledge/concepts/matrices", json={"in_curriculum": True})
    assert get(client, "/knowledge/concepts", curriculum=1)["total"] == 2


def test_manual_evidence(client):
    path = f"{API}/knowledge/evidence"
    body = {"slug": "kv-cache", "strength": "demonstrated", "kind": "verified", "note": "Derived the formula"}
    added = client.post(path, json=body)
    assert added.status_code == 201 and added.json()["status"] == "verified"
    assert client.post(path, json={**body, "note": None}).status_code == 422
    missing = {**body, "source_type": "project", "source_id": "x"}
    assert client.post(path, json=missing).status_code == 422


def test_custom_concept(client):
    path = f"{API}/knowledge/concepts"
    body = {"name": "Lookahead scheduling", "domain": "inference", "aliases": ["lookahead"]}
    created = client.post(path, json=body)
    assert created.status_code == 201 and created.json()["slug"] == "lookahead-scheduling"
    assert client.post(path, json=body).status_code == 409
    assert client.post(path, json={"name": "Zed", "domain": "nope"}).status_code == 422
    # Custom concepts are recognised in what is recorded afterwards.
    activity = client.post(f"{API}/activities", json={"kind": "built", "title": "Added lookahead"}).json()
    assert [c["slug"] for c in activity["concepts"]] == ["lookahead-scheduling"]
    assert get(client, "/knowledge/concepts/lookahead-scheduling")["status"] == "implemented"


def test_development_marks_count_as_inferred_only(client, conn):
    conn.execute(
        "INSERT INTO developments(id, kind, title, primary_url, first_seen_at, last_updated_at, event_at, "
        "concepts_json) VALUES ('dev_1','paper','JEPA note','https://example.com/1','2026-12-30T00:00:00Z',"
        "'2026-12-30T00:00:00Z','2026-12-30T00:00:00Z','[\"jepa\"]')"
    )
    conn.commit()
    mark = {"entity_type": "development", "entity_id": "dev_1"}
    client.post(f"{API}/marks", json={**mark, "seen": True})
    assert get(client, "/knowledge/concepts/jepa")["status"] == "encountered"
    client.post(f"{API}/marks", json={**mark, "explored": True})
    assert get(client, "/knowledge/concepts/jepa")["status"] == "explored"
    client.post(f"{API}/marks", json={**mark, "explored": False, "seen": False})
    assert get(client, "/knowledge/concepts/jepa")["status"] == "unexplored"
