"""Round trips through the real app: import, correct, recompute, delete."""

import base64
import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "personal"
SAMPLE = (FIXTURES / "sample_chat.txt").read_text()
EARLIER = (FIXTURES / "earlier_chat.txt").read_text()
FAKE_KEY = "sk-proj-FAKEfake1234567890FAKEfake1234567890"
API = "/api/v1"


def call(client, method, path, status=200, **kwargs):
    response = client.request(method, API + path, **kwargs)
    assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text}"
    return response.json()


def preview(client, text=None, **body):
    return call(client, "POST", "/imports/preview", json={"text": text, **body})


def confirm(client, shown, **extra):
    conversations = [{"temp_id": c["temp_id"], "include": True, **extra} for c in shown["conversations"]]
    return call(
        client,
        "POST",
        "/imports/confirm",
        json={"preview_id": shown["preview_id"], "conversations": conversations},
    )


def import_text(client, text, **extra):
    return confirm(client, preview(client, text), **extra)


def concept(client, slug):
    return call(client, "GET", f"/knowledge/concepts/{slug}")


def database_text(conn) -> str:
    """Every stored string, to prove a secret is nowhere."""
    conn.commit()
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    return "\n".join(
        str(value) for table in tables for row in conn.execute(f'SELECT * FROM "{table}"') for value in row
    )


def test_preview_shows_redactions_and_findings_without_storing_a_conversation(client, conn):
    shown = preview(client, SAMPLE)
    (item,) = shown["conversations"]
    assert item["origin"] == "chatgpt" and item["duplicate"] == {"status": "new", "existing_id": None}
    assert shown["expires_at"] == "2026-12-31T07:00:00Z"
    (redaction,) = item["redactions"]
    turn = item["turns"][redaction["turn_idx"]]
    assert redaction["kind"] == "api_key" and turn["text"][redaction["start"] : redaction["end"]] == FAKE_KEY
    kinds = {f["kind"] for f in item["findings"]}
    assert {"misunderstanding", "delegated_task", "accepted_without_question", "decision"} <= kinds
    assert all(FAKE_KEY not in f["text"] for f in item["findings"])
    assert call(client, "GET", "/conversations")["total"] == 0


def test_confirm_stores_redacted_text_and_drops_the_raw_preview(client, conn):
    result = import_text(client, SAMPLE)
    assert len(result["created"]) == 1 and not result["duplicates"]
    assert FAKE_KEY not in database_text(conn)
    detail = call(client, "GET", f"/conversations/{result['created'][0]}")
    assert "[redacted API key]" in detail["turns"][4]["text"]
    assert detail["subject"] == "inference" and detail["turn_count"] == 9
    assert conn.execute("SELECT count(*) FROM import_previews").fetchone()[0] == 0


def test_confirm_is_idempotent(client, conn):
    shown = preview(client, SAMPLE)
    first = confirm(client, shown)
    assert confirm(client, shown) == first
    assert call(client, "GET", "/conversations")["total"] == 1


def test_duplicate_is_not_stored_twice(client):
    first = import_text(client, SAMPLE)
    shown = preview(client, "\n\n" + SAMPLE.replace("Great, thanks!", "Great,   thanks!"))
    assert shown["conversations"][0]["duplicate"] == {
        "status": "duplicate",
        "existing_id": first["created"][0],
    }
    again = confirm(client, shown)
    assert again == {"created": [], "duplicates": first["created"], "revisions": []}


def export(text_of_answer):
    return json.dumps(
        {
            "title": "Cache",
            "messages": [
                {"role": "user", "content": "How does the KV cache work?"},
                {"role": "assistant", "content": text_of_answer},
            ],
            "id": "thread-1",
        }
    )


def test_revision_replaces_the_old_version_without_counting_twice(client):
    files = lambda body: [{"name": "c.json", "content": body}]
    first = confirm(client, preview(client, files=files(export("It stores keys."))))
    shown = preview(client, files=files(export("It stores keys and values.")))
    assert shown["conversations"][0]["duplicate"]["status"] == "revision"
    second = confirm(client, shown)
    assert second["revisions"] and not second["created"]
    listed = call(client, "GET", "/conversations")
    assert [c["id"] for c in listed["items"]] == second["revisions"]
    assert concept(client, "kv-cache")["mentions"] == 1
    detail = call(client, "GET", f"/conversations/{second['revisions'][0]}")
    assert [r["id"] for r in detail["revisions"]] == first["created"]
    # Deleting the newer version brings the older one back.
    call(client, "DELETE", f"/conversations/{second['revisions'][0]}")
    assert [c["id"] for c in call(client, "GET", "/conversations")["items"]] == first["created"]
    assert concept(client, "kv-cache")["mentions"] == 1


def test_owner_can_undo_and_add_redactions_and_edit_findings(client, conn):
    shown = preview(client, SAMPLE)
    item = shown["conversations"][0]
    text = item["turns"][0]["text"]
    start = text.index("Qwen 32B")
    decision = next(f for f in item["findings"] if f["kind"] == "decision")
    idea = next(f for f in item["findings"] if f["kind"] == "follow_up")
    result = confirm(
        client,
        shown,
        redactions={"accept": [], "custom": [{"turn_idx": 0, "start": start, "end": start + 8}]},
        findings=[
            {"id": decision["id"], "include": True, "text": "I chose AWQ for serving", "concept_slug": "awq"},
            {"id": idea["id"], "include": False},
        ],
        title="Serving setup",
    )
    detail = call(client, "GET", f"/conversations/{result['created'][0]}")
    assert "Qwen 32B" not in json.dumps(detail) and FAKE_KEY in detail["turns"][4]["text"]
    by_id = {f["id"]: f for f in detail["findings"]}
    assert by_id[decision["id"]]["status"] == "edited" and by_id[idea["id"]]["status"] == "rejected"
    titles = [a["title"] for a in call(client, "GET", "/activities")["items"]]
    assert "I chose AWQ for serving" in titles
    assert not any("acceptance rate tomorrow" in t for t in titles)


def test_role_review_reanalyses_with_the_owners_labels(client):
    shown = preview(client, "I deployed continuous batching on our server yesterday.")
    item = shown["conversations"][0]
    assert item["needs_role_review"] and item["turns"][0]["role"] == "unknown"
    assert not any(f["kind"] == "familiar_concept" for f in item["findings"])
    result = confirm(client, shown, roles={"0": "user"})
    detail = call(client, "GET", f"/conversations/{result['created'][0]}")
    assert detail["turns"][0]["role"] == "user"
    assert any(f["kind"] == "familiar_concept" for f in detail["findings"])


def test_rejecting_a_finding_recomputes_knowledge(client):
    result = import_text(client, SAMPLE)
    assert concept(client, "batching")["status"] == "needs_attention"
    findings = call(client, "GET", "/findings", params={"kind": "misunderstanding"})["items"]
    changed = call(client, "PATCH", f"/findings/{findings[0]['id']}", json={"status": "rejected"})
    assert changed["status"] == "rejected"
    assert concept(client, "batching")["status"] == "explored"
    # Re-assigning a finding moves its evidence to the other concept.
    call(
        client,
        "PATCH",
        f"/findings/{findings[0]['id']}",
        json={"status": "confirmed", "concept_slug": "prefill"},
    )
    assert concept(client, "prefill")["status"] == "needs_attention"
    assert result["created"]


def test_ai_mentions_only_reach_encountered(client):
    import_text(client, "User: How are you?\nAssistant: We could discuss paged attention and Medusa heads.")
    assert concept(client, "paged-attention")["status"] == "encountered"
    assert concept(client, "medusa")["status"] == "encountered"
    assert concept(client, "mixture-of-experts")["status"] == "unexplored"


def test_second_import_finds_the_repeated_question(client):
    import_text(client, EARLIER)
    item = preview(client, SAMPLE)["conversations"][0]
    repeated = [f for f in item["findings"] if f["kind"] == "repeated_question"]
    assert repeated and "Speculative decoding basics" in repeated[0]["basis"]


def test_search_filters_and_delete(client, conn):
    result = import_text(client, SAMPLE)
    cid = result["created"][0]
    assert call(client, "GET", "/conversations", params={"q": "AWQ"})["total"] == 1
    assert call(client, "GET", "/conversations", params={"q": "zebra"})["total"] == 0
    assert call(client, "GET", "/conversations", params={"origin": "claude"})["total"] == 0
    assert (
        call(client, "GET", "/conversations", params={"subject": "inference", "from": "2026-12-31"})["total"]
        == 1
    )
    assert call(client, "GET", "/conversations", params={"to": "2026-12-30"})["total"] == 0
    patched = call(client, "PATCH", f"/conversations/{cid}", json={"model": "gpt-5", "title": "Renamed"})
    assert (patched["model"], patched["title"]) == ("gpt-5", "Renamed")
    hits = call(client, "GET", "/search", params={"q": "Renamed"})["items"]
    assert any(h["entity_id"] == cid and h["route"] == f"/me/conversations/{cid}" for h in hits)
    removed = call(client, "DELETE", f"/conversations/{cid}")
    assert removed["deleted"] and removed["affected"]["turns"] == 9
    assert concept(client, "batching")["status"] == "unexplored"
    assert call(client, "GET", "/activities")["total"] == 0
    assert call(client, "GET", "/search", params={"q": "Renamed"})["items"] == []


def test_multiple_conversations_and_files_in_one_preview(client):
    encoded = base64.b64encode(b"Me: What is HBM?\nAI: Memory.").decode()
    shown = preview(
        client,
        EARLIER + "\n=====\nYou said:\nWhat is CUDA?\nChatGPT said:\nA platform.",
        files=[{"name": "c.md", "content": encoded, "encoding": "base64"}],
    )
    assert len(shown["conversations"]) == 3
    assert len(confirm(client, shown)["created"]) == 3


def test_cancel_and_expiry_delete_the_raw_text(client, conn, monkeypatch):
    shown = preview(client, SAMPLE)
    assert call(client, "POST", "/imports/cancel", json={"preview_id": shown["preview_id"]})["cancelled"]
    assert FAKE_KEY not in database_text(conn)
    shown = preview(client, SAMPLE)
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T07:00:01Z")
    call(client, "GET", "/conversations")  # any personal request purges what has expired
    assert FAKE_KEY not in database_text(conn)
    gone = call(
        client,
        "POST",
        "/imports/confirm",
        status=404,
        json={"preview_id": shown["preview_id"], "conversations": []},
    )
    assert "expired" in gone["message"]


def test_idempotency_cache_never_keeps_raw_text(client, conn):
    headers = {"Idempotency-Key": "preview-1"}
    shown = call(client, "POST", "/imports/preview", json={"text": SAMPLE}, headers=headers)
    confirm(client, shown)
    assert FAKE_KEY not in database_text(conn)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"text": "   "}, 422),
        ({"files": [{"name": "a.json", "content": "{"}]}, 422),
        ({"files": [{"name": "a.zip", "content": "UEsDBA==", "encoding": "base64"}]}, 422),
        ({"files": [{"name": "a.txt", "content": "!!", "encoding": "base64"}]}, 422),
        ({"text": "a" * (5 * 1024 * 1024 + 1)}, 422),
    ],
)
def test_bad_input(client, body, status):
    error = call(client, "POST", "/imports/preview", status=status, json=body)
    assert error["code"] == "invalid" and error["message"]


def test_bad_choices_change_nothing(client):
    shown = preview(client, SAMPLE)
    base = {"preview_id": shown["preview_id"]}
    temp = shown["conversations"][0]["temp_id"]
    for conversations in (
        [{"temp_id": "nope"}],
        [{"temp_id": temp, "project_id": "prj_missing"}],
        [{"temp_id": temp, "findings": [{"id": "fnd_nope"}]}],
        [
            {
                "temp_id": temp,
                "redactions": {"accept": [], "custom": [{"turn_idx": 0, "start": 5, "end": 9999}]},
            }
        ],
    ):
        call(client, "POST", "/imports/confirm", status=422, json={**base, "conversations": conversations})
    assert call(client, "GET", "/conversations")["total"] == 0


def test_external_analysis_is_off_by_default(client):
    shown = preview(client, SAMPLE)
    path = f"/imports/{shown['preview_id']}/analyse-external"
    assert call(client, "POST", path, status=409)["code"] == "external_processing_off"


def test_external_analysis_sends_only_redacted_turns_and_adds_proposals(client, monkeypatch):
    from server import providers

    call(client, "PATCH", "/settings", json={"external_processing": True})
    shown = preview(client, SAMPLE)
    temp = shown["conversations"][0]["temp_id"]
    path = f"/imports/{shown['preview_id']}/analyse-external"
    dry = call(client, "POST", path + "?dry_run=1")
    body = dry["payload"]["messages"][1]["content"]  # the exact request that would be sent
    assert FAKE_KEY not in json.dumps(dry["payload"]) and "[redacted API key]" in body
    assert dry["cost_usd"] is None  # no rates configured
    assert call(client, "POST", path, status=503)["code"] == "provider_unavailable"

    sent = {}

    def fake(conn, *, user_payload, meta, **kwargs):
        sent.update(user_payload)
        meta["cost_usd"] = 0.002
        return {
            "findings": [
                {"temp_id": temp, "kind": "idea", "text": "Cache prompts", "turn_idxs": [8]},
                # Claims about the owner that cite only AI turns are dropped.
                {"temp_id": temp, "kind": "familiar_concept", "text": "Knows HBM", "turn_idxs": [1]},
                {"temp_id": "other", "kind": "idea", "text": "x", "turn_idxs": [0]},
            ]
        }

    monkeypatch.setattr(providers, "complete_json", fake)
    done = call(client, "POST", path)
    assert sent == json.loads(body) == done["payload"] and done["cost_usd"] == 0.002
    proposed = [
        f for f in done["preview"]["conversations"][0]["findings"] if f["basis"].startswith("external")
    ]
    assert [(f["text"], f["status"], f["confidence"]) for f in proposed] == [
        ("Cache prompts", "proposed", "low")
    ]


def test_a_background_job_deletes_the_raw_text_at_expiry(client, conn, monkeypatch):
    from server import jobs

    preview(client, SAMPLE)
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T07:00:02Z")
    jobs.run_pending()
    assert FAKE_KEY not in database_text(conn)
    assert conn.execute("SELECT count(*) FROM import_previews").fetchone()[0] == 0


def test_expired_raw_text_goes_even_when_the_request_fails(client, conn, monkeypatch):
    shown = preview(client, SAMPLE)
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T07:00:01Z")
    body = {"preview_id": shown["preview_id"], "conversations": []}
    call(client, "POST", "/imports/confirm", status=404, json=body)
    assert FAKE_KEY not in database_text(conn)


def test_confusion_is_not_cleared_by_work_logged_before_it(client, monkeypatch):
    call(
        client,
        "POST",
        "/activities",
        status=201,
        json={"kind": "built", "title": "x", "concepts": ["softmax"]},
    )
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T07:30:00Z")
    report = {"self_report": {"understood": False}}
    assert call(client, "PATCH", "/knowledge/concepts/softmax", json=report)["status"] == "needs_attention"


def test_owner_added_findings_in_confirm_and_later(client):
    shown = preview(client, SAMPLE)
    added = {
        "id": "added-1",
        "include": True,
        "kind": "decision",
        "text": "Keep one card",
        "concept_slug": None,
    }
    blank = {"id": "added-2", "include": True, "kind": "idea", "text": "", "concept_slug": ""}
    result = confirm(client, shown, findings=[added, blank])
    cid = result["created"][0]
    mine = [
        f for f in call(client, "GET", f"/conversations/{cid}")["findings"] if f["basis"].startswith("owner")
    ]
    assert [(f["kind"], f["text"], f["status"]) for f in mine] == [("decision", "Keep one card", "confirmed")]
    assert call(client, "GET", "/dependency")["independent_decisions"] == 2
    body = {
        "conversation_id": cid,
        "kind": "familiar_concept",
        "text": "I use HBM daily",
        "concept_slug": "gpu-memory",
        "turn_idxs": [0, 99],
    }
    made = call(client, "POST", "/findings", 201, json=body)
    assert made["turn_idxs"] == [0] and made["concept"]["status"] == "explored"  # still only inferred
    call(client, "POST", "/findings", 422, json={**body, "concept_slug": "nope"})
    call(client, "POST", "/findings", 404, json={**body, "conversation_id": "cnv_x"})
