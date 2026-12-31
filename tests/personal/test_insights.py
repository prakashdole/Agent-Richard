"""Gap rules, AI-dependency numbers and analytics windows."""

import json
from pathlib import Path

import pytest

from server.personal import gaps as gap_rules

API = "/api/v1"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "personal"


def call(client, method, path, status=200, **kwargs):
    response = client.request(method, API + path, **kwargs)
    assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text}"
    return response.json()


def chat(client, title, *messages, at="2026-12-30T06:00:00Z", origin="chatgpt", **extra):
    """messages alternate owner, AI, owner, AI …"""
    body = {
        "title": title,
        "origin": origin,
        "created_at": at,
        "messages": [
            {"role": "user" if i % 2 == 0 else "assistant", "content": m} for i, m in enumerate(messages)
        ],
    }
    shown = call(
        client, "POST", "/imports/preview", json={"files": [{"name": "c.json", "content": json.dumps(body)}]}
    )
    choices = [{"temp_id": c["temp_id"], **extra} for c in shown["conversations"]]
    body = {"preview_id": shown["preview_id"], "conversations": choices}
    return call(client, "POST", "/imports/confirm", json=body)["created"][0]


def log(client, title, **body):
    return call(client, "POST", "/activities", 201, json={"kind": "built", "title": title, **body})


def gaps(client, kind=None):
    found = call(client, "GET", "/knowledge/gaps")
    return [g for g in found if kind is None or g["kind"] == kind]


def understood(client, slug):
    call(client, "PATCH", f"/knowledge/concepts/{slug}", json={"self_report": {"understood": True}})


def concepts_in(items):
    return [g["concept"]["slug"] for g in items if g["concept"]]


def experiment(client, title, day, **body):
    body = {"title": title, "run_at": day, "engine": "vLLM", **body}
    return call(client, "POST", "/experiments", 201, json=body)


def speculative(client, *days):
    for day in days:
        experiment(client, f"Run {day}", day, spec_decoding={"method": "EAGLE"})


def shallow_titles(client):
    return [g["title"] for g in gaps(client, "shallow_area")]


def test_no_records_means_no_gaps(client):
    assert gaps(client) == []


def test_the_spec_example_used_but_one_part_unexplored(client):
    for number in range(3):
        chat(client, f"c{number}", f"I tuned speculative decoding, run {number}.", "Noted.")
    speculative(client, "2026-12-20", "2026-12-21")
    hit = next(g for g in gaps(client, "shallow_area") if "Speculative decoding" in g["title"])
    assert hit["sentence"] == (
        "You've discussed Speculative decoding 3 times and have 2 records of using it. However, there's no "
        "recorded evidence that you've explored one part of it: Speculative acceptance algorithm."
    )
    assert hit["concept"]["slug"] == "speculative-acceptance-algorithm"
    assert [(n["value"], n["label"]) for n in hit["numbers"]] == [
        (3, "Records that discuss it"),
        (2, "Records of practical use"),
    ]
    assert hit["evidence"]
    understood(client, "speculative-acceptance-algorithm")
    assert not any("Speculative decoding" in title for title in shallow_titles(client))


def test_shallow_needs_two_applied_records_on_two_days(client):
    speculative(client, "2026-12-20", "2026-12-20")
    assert shallow_titles(client) == []
    speculative(client, "2026-12-21")
    assert "Speculative decoding: a part is unexplored" in shallow_titles(client)


@pytest.mark.parametrize(
    ("days", "fires"),
    [
        ((20, 20, 21, 21), False),  # four discussions
        ((20, 20, 20, 20, 20), False),  # five, all on one day
        ((20, 20, 20, 20, 21), True),
    ],
)
def test_shallow_needs_five_discussions_on_two_days(client, days, fires):
    for number, day in enumerate(days):
        text = f"I looked at speculative decoding, note {number}."
        chat(client, f"c{number}", text, "Noted.", at=f"2026-12-{day}T06:00:00Z")
    assert ("Speculative decoding: a part is unexplored" in shallow_titles(client)) is fires


def test_ai_mentions_never_count_as_discussions(client):
    for number in range(6):
        chat(
            client,
            f"c{number}",
            f"Tell me more, {number}.",
            "Speculative decoding.",
            at=f"2026-12-{20 + number}T06:00:00Z",
        )
    assert shallow_titles(client) == []


def test_missing_records_alone_never_make_a_foundation_gap(client):
    log(client, "Served a quantised model", concepts=["quantisation", "speculative-decoding", "ai-economics"])
    for number in range(4):
        chat(client, f"c{number}", f"I run vLLM with a KV cache, service {number}.", "Fine.")
    for kind in (
        "missing_math_foundation",
        "missing_prerequisite",
        "advanced_without_fundamentals",
        "frequent_not_understood",
    ):
        assert gaps(client, kind) == [], kind


def test_confusion_gives_the_maths_foundation_under_it(client):
    chat(
        client,
        "c",
        "I don't understand why the acceptance rate matters.",
        "It decides how often drafts pass.",
    )
    maths = gaps(client, "missing_math_foundation")
    assert sorted(concepts_in(maths)) == ["conditional-probability", "probability-distributions"]
    assert maths[0]["sentence"] == (
        "Your records show confusion or questions about Speculative acceptance algorithm, which builds on "
        f"{maths[0]['concept']['name']}. There is no recorded evidence that you understand "
        f"{maths[0]['concept']['name']}."
    )
    assert [r["id"] for r in maths[0]["blocks"]] == ["speculative-acceptance-algorithm"]
    understood(client, "conditional-probability")
    assert concepts_in(gaps(client, "missing_math_foundation")) == ["probability-distributions"]
    understood(client, "speculative-acceptance-algorithm")  # the confusion is resolved
    assert gaps(client, "missing_math_foundation") == []


@pytest.mark.parametrize(
    ("question", "trouble"),
    [
        ("What is the acceptance rate?", True),
        ("What does the acceptance rate mean?", True),
        ("How does the acceptance rate work?", True),
        ("How does the acceptance rate work in vLLM?", False),
        ("What acceptance rate did we measure on Tuesday?", False),
        ("Is the acceptance rate logged anywhere?", False),
    ],
)
def test_only_a_what_is_it_question_counts_as_trouble(client, question, trouble):
    chat(client, "c", question, "Sure.")
    assert bool(gaps(client, "missing_math_foundation")) is trouble


def test_school_basics_are_never_assumed_missing(client):
    chat(client, "c", "I'm confused about entropy.", "It measures surprise.")
    found = concepts_in(gaps(client, "missing_math_foundation"))
    assert found == ["probability-distributions"]  # logarithms is also needed, but it is school-level
    # Confusion about the basic itself is evidence, so then it may be named.
    chat(client, "d", "I'm confused about logarithms.", "A power in reverse.")
    assert "logarithms" in concepts_in(gaps(client, "missing_math_foundation"))


def test_trouble_in_used_work_is_reported_as_fundamentals_not_shown(client):
    log(client, "Quantised the model", day="2026-12-01", concepts=["quantisation"])
    assert gaps(client, "advanced_without_fundamentals") == []
    chat(client, "c", "I'm still confused about quantisation.", "Fewer bits.")
    (hit,) = gaps(client, "advanced_without_fundamentals")
    assert hit["concept"]["slug"] == "quantisation" and "You've used Quantisation" in hit["sentence"]
    assert gaps(client, "missing_prerequisite") == []  # named once, under the concept you use


def test_missing_prerequisite_says_what_it_blocks(client):
    call(client, "POST", "/projects", 201, json={"name": "Gateway", "technologies": ["KV cache"]})
    chat(client, "c", "I don't understand the KV cache.", "It stores keys and values.")
    hit = next(g for g in gaps(client, "missing_prerequisite") if g["concept"]["slug"] == "attention")
    assert [(r["type"], r["title"]) for r in hit["blocks"]] == [
        ("concept", "KV cache"),
        ("project", "Gateway"),
    ]


def test_frequent_needs_trouble_and_asking_is_reported_as_asking(client):
    for number, question in enumerate(
        ("How does the KV cache grow?", "Where does the KV cache live?", "Can the KV cache be shared?")
    ):
        chat(client, f"c{number}", question, "Here is an answer.")
    assert gaps(client, "frequent_not_understood") == []
    asked = gaps(client, "repeated_asking")
    assert asked[0]["sentence"] == "You've asked AI about KV cache 3 times across 3 conversations."
    chat(client, "c3", "What is a KV cache?", "Stored keys and values.")
    hit = gaps(client, "frequent_not_understood")
    assert concepts_in(hit) == ["kv-cache"] and "come across KV cache 4 times" in hit[0]["sentence"]
    understood(client, "kv-cache")
    assert not gaps(client, "frequent_not_understood")


def test_thin_evidence_is_said_out_loud(client, monkeypatch):
    log(client, "Work", concepts=["cuda", "gpu-kernels", "gpu-memory"])
    assert gaps(client)[0]["caveats"] == [
        (
            "Based on 0 imported conversations. That is little to go on: something missing from your record may "
            "simply not have been imported."
        )
    ]
    chat(client, "c", "I use CUDA daily.", "Good.")
    assert gaps(client)[0]["caveats"][0].startswith("Based on 1 imported conversation.")
    monkeypatch.setattr(gap_rules, "THIN", 1)
    assert gaps(client)[0]["caveats"] == []


def test_strong_area_and_practice_without_study(client, monkeypatch):
    log(client, "Work", concepts=["cuda", "gpu-kernels", "gpu-memory"])
    strong = gaps(client, "strong_area")
    assert [g["domain"] for g in strong] == ["gpu-computing"] and "3 of" in strong[0]["sentence"]
    assert gaps(client, "practice_theory_mismatch") == []  # too little imported to say
    monkeypatch.setattr(gap_rules, "THIN", 0)
    assert [g["domain"] for g in gaps(client, "practice_theory_mismatch")] == ["gpu-computing"]
    for slug_word in ("CUDA", "GPU kernel", "VRAM"):
        chat(client, slug_word, f"How does {slug_word} work?", "Like this.")
    assert not gaps(client, "practice_theory_mismatch")


def test_stale_topics(client):
    log(client, "Old one", day="2026-09-01", concepts=["lora"])
    log(client, "Old two", day="2026-09-02", concepts=["lora"])
    assert gaps(client, "stale_topic") == []  # nothing recorded lately at all: silence says nothing
    log(client, "Recent", concepts=["cuda"])
    hit = gaps(client, "stale_topic")
    assert concepts_in(hit) == ["lora"]
    assert hit[0]["sentence"] == "Nothing recorded about LoRA for 120 days (last on 2026-09-02)."
    log(client, "Adapters", concepts=["multi-lora"])  # built on LoRA, so LoRA is in use
    assert not gaps(client, "stale_topic")


def test_industry_concepts_never_encountered(client, conn):
    for number in range(3):
        conn.execute(
            "INSERT INTO developments(id, kind, title, primary_url, first_seen_at, last_updated_at, event_at, "
            "concepts_json) VALUES (?,'paper','JEPA',?,?,?,?,'[\"jepa\", \"softmax\", \"fractions\"]')",
            (f"dev_{number}", f"https://example.com/{number}", *["2026-12-20T00:00:00Z"] * 3),
        )
    conn.commit()
    hit = gaps(client, "industry_never_encountered")
    assert sorted(concepts_in(hit)) == ["jepa", "softmax"]  # never a school-level basic
    assert "3 developments" in hit[0]["sentence"]
    log(client, "Attention kernel", concepts=["attention"])  # attention stands on softmax
    assert concepts_in(gaps(client, "industry_never_encountered")) == ["jepa"]
    log(client, "Read about it", kind="studied", concepts=["jepa"])
    assert not gaps(client, "industry_never_encountered")


@pytest.mark.parametrize("self_report", [True, False])
def test_real_practice_is_not_read_as_beginner(client, self_report):
    """The owner's chat and one experiment, with and without a self-report."""
    text = (FIXTURES / "sample_chat.txt").read_text()
    shown = call(client, "POST", "/imports/preview", json={"text": text})
    choices = [{"temp_id": shown["conversations"][0]["temp_id"]}]
    call(
        client, "POST", "/imports/confirm", json={"preview_id": shown["preview_id"], "conversations": choices}
    )
    if self_report:
        understood(client, "speculative-decoding")
    experiment(
        client,
        "Lead check",
        "2026-12-31",
        model_name="Qwen 32B",
        gpu="H100",
        aggregate_tps=1000,
        hourly_cost_usd=2.5,
    )
    found = gaps(client)
    assert {g["kind"] for g in found} == {"strong_area"}
    assert not {"fractions", "ratios", "large-language-models"} & set(concepts_in(found))


def test_sample_workspace_keeps_sensible_gaps(client):
    found = client.get(f"{API}/knowledge/gaps", headers={"X-Richard-Workspace": "sample"}).json()
    named = {(g["kind"], g["concept"]["slug"] if g["concept"] else g["domain"]) for g in found}
    assert {
        ("shallow_area", "speculative-acceptance-algorithm"),
        ("frequent_not_understood", "kv-cache"),
        ("missing_prerequisite", "attention"),
        ("repeated_asking", "kv-cache"),
        ("stale_topic", "lora"),
        ("strong_area", "inference"),
    } <= named
    assert not {"fractions", "ratios", "algebra", "large-language-models"} & {concept for _, concept in named}
    assert len(found) <= 14 and all(g["caveats"] for g in found)


ANSWER = "Here is the full plan for the change. " * 15


def test_dependency_numbers(client):
    pid = call(client, "POST", "/projects", 201, json={"name": "Gateway"})["id"]
    chat(
        client,
        "work",
        "Write a Python script that calls the API.",
        ANSWER,
        "ok",
        "Anything else?",
        "Fix the traceback in my server.",
        ANSWER,
        "Are you sure that is right?",
        "Yes.",
        "I've decided to go with a queue.",
        "Fine.",
        "I figured out that the timeout was wrong.",
        "Good.",
        project_id=pid,
    )
    log(client, "Alone", ai_assisted="none", project_id=pid)
    log(client, "Helped", ai_assisted="most", project_id=pid)
    log(client, "Unknown", project_id=pid)
    report = call(client, "GET", "/dependency")
    assert report["conversations"] == 1
    assert report["delegated"] == {
        "research": 0, "planning": 0, "coding": 1, "debugging": 1, "writing": 0, "other": 0,
    }  # fmt: skip
    assert report["independent_decisions"] == 1
    assert report["suggestions"] == {"questioned": 1, "verified": 0, "accepted_directly": 1, "of": 5}
    (model,) = report["by_model"]
    assert model["origin"] == "chatgpt" and model["purposes"]["coding"] == 1
    week = next(w for w in report["by_week"] if w["week"] == "2026-12-28")
    assert (week["delegated"], week["independent"]) == (2, 2)
    assert (week["assisted_activities"], week["independent_activities"]) == (1, 1)
    assert week["independent_share"] == 0.5
    assert "1 conversation you imported" in report["caveats"][0]
    # 2 delegated + 1 AI-assisted against decision, insight and 1 unaided activity.
    share = call(client, "GET", f"/projects/{pid}")["ai_share"]
    assert share["estimate"] == 0.5 and "3 task(s)" in share["basis"]
    assert report["ai_heavy_projects"][0]["ai_share"] == 0.5
    call(client, "PATCH", f"/projects/{pid}", json={"ai_share_owner": 0.1})
    assert call(client, "GET", "/dependency")["ai_heavy_projects"] == []
    call(client, "GET", "/dependency", 422, params={"from": "2027-01-01", "to": "2026-01-01"})


def test_dependency_corrections_recompute(client):
    cid = chat(client, "work", "Write a Python script for the server.", "Done.")
    finding = call(client, "GET", "/findings", params={"kind": "delegated_task"})["items"][0]
    call(client, "PATCH", f"/findings/{finding['id']}", json={"delegation": "research"})
    assert call(client, "GET", "/dependency")["delegated"]["research"] == 1
    call(client, "PATCH", f"/findings/{finding['id']}", json={"status": "rejected"})
    assert sum(call(client, "GET", "/dependency")["delegated"].values()) == 0
    call(client, "DELETE", f"/conversations/{cid}")
    assert call(client, "GET", "/dependency")["conversations"] == 0


def test_prompt_transfer_is_counted_between_models(client):
    prompt = "Explain the trade offs between static batching and continuous batching for one small serving team today"
    chat(client, "one", prompt, "Answer.", at="2026-12-20T06:00:00Z")
    chat(client, "two", prompt, "Another answer.", at="2026-12-21T06:00:00Z", origin="claude")
    (transfer,) = call(client, "GET", "/dependency")["prompt_transfers"]
    assert (transfer["from"], transfer["to"], transfer["count"]) == ("chatgpt", "claude", 1)
    assert transfer["examples"][0]["type"] == "conversation"


@pytest.mark.parametrize(
    ("period", "bounds"),
    [
        ("week", ("2026-12-28", "2027-01-03", "2026-12-21", "2026-12-27")),
        ("month", ("2026-12-01", "2026-12-31", "2026-11-01", "2026-11-30")),
        ("quarter", ("2026-10-01", "2026-12-31", "2026-07-01", "2026-09-30")),
    ],
)
def test_analytics_periods(client, period, bounds):
    shown = call(client, "GET", "/analytics", params={"period": period})
    assert (shown["from"], shown["to"], shown["previous_from"], shown["previous_to"]) == bounds


def test_analytics_windows_split_at_kolkata_midnight(client):
    # 27 Dec 18:00Z is Sunday 23:30 in Kolkata; 19:00Z is already Monday 00:30.
    chat(client, "sunday", "How does CUDA work?", "So.", at="2026-12-27T18:00:00Z", origin="claude")
    chat(client, "monday", "How does CUDA work on a GPU?", "So.", at="2026-12-27T19:00:00Z")
    week = call(client, "GET", "/analytics", params={"period": "week"})
    assert [(m["origin"], m["conversations"], m["previous"]) for m in week["top_models"]] == [
        ("chatgpt", 1, 0)
    ]
    cuda = next(t for t in week["top_topics"] if t["concept"]["slug"] == "cuda")
    assert (cuda["count"], cuda["previous"]) == (1, 1)
    earlier = call(client, "GET", "/analytics", params={"period": "week", "anchor": "2026-12-27"})
    assert [m["origin"] for m in earlier["top_models"]] == ["claude"]


def test_analytics_contents(client):
    pid = call(client, "POST", "/projects", 201, json={"name": "Gateway"})["id"]
    log(client, "Kernel", concepts=["cuda"], ai_assisted="none", project_id=pid)
    log(client, "Read", kind="studied", concepts=["matrices"], ai_assisted="some")
    shown = call(client, "GET", "/analytics", params={"period": "week"})
    assert shown["practical_vs_theoretical"] == {"practical": 1, "theoretical": 1}
    assert shown["assisted_vs_independent"] == {"assisted": 1, "independent": 1, "unknown": 0}
    assert shown["research_consistency"] == {"active_days": 1, "days": 4}
    assert shown["active_projects"] == [{"project": {"id": pid, "name": "Gateway"}, "activities": 1}]
    assert shown["curriculum"]["explored_or_above"] == 2 and shown["curriculum"]["demonstrated"] == 1
    assert shown["strongest_domains"][0]["domain"] == "gpu-computing"
    assert shown["milestones"][0]["title"] == "First practical record for CUDA"
    growth = {g["domain"]: g for g in shown["growth_by_domain"]}["gpu-computing"]
    assert growth["before"]["implemented"] == 0 and growth["after"]["implemented"] == 1
    assert {r["concept"]["slug"] for r in shown["interests"]["rising"]} == {"cuda", "matrices"}
