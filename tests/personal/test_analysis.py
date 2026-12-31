"""Every analysis rule, with a case that fires and a near miss that must not."""

from pathlib import Path

import pytest

from server.personal import analysis, parsers

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "personal"


def turns(*messages):
    """messages alternate by prefix: "U:" owner, "A:" AI."""
    roles = {"U": "user", "A": "assistant", "?": "unknown"}
    return [{"idx": i, "role": roles[m[0]], "text": m[2:].strip()} for i, m in enumerate(messages)]


def run(*messages, history=None, **kwargs):
    return analysis.analyse(turns(*messages), history or analysis.History(), **kwargs)


def found(result, kind):
    return [f for f in result.findings if f["kind"] == kind]


LONG = "A" + "n explanation of the idea in detail. " * 20


@pytest.mark.parametrize(
    ("kind", "positive", "negative"),
    [
        ("question", ["U: How does the KV cache grow"], ["U: What a great day!"]),
        ("question", ["U: Explain cross entropy to me"], ["U: When I run it, the server starts."]),
        (
            "delegated_task",
            ["U: Please write a Python function that parses the logs"],
            ["U: How do I write a Python function?"],
        ),
        ("delegated_task", ["U: Compare vLLM and SGLang for our workload"], ["U: Make sense?"]),
        (
            "struggle",
            ["U: I still don't understand why the acceptance rate matters"],
            ["U: I understand why the acceptance rate matters"],
        ),
        (
            "decision",
            ["U: I've decided to go with SGLang for the pilot."],
            ["U: Should we go with SGLang for the pilot?"],
        ),
        ("decision", ["U: We'll use AWQ weights."], ["U: If we'll use AWQ weights then memory drops."]),
        (
            "idea",
            ["U: What if we build a queue that batches by prompt length?"],
            ["U: What does a queue do?"],
        ),
        (
            "independent_insight",
            ["U: I figured out that the KV cache was the limit."],
            ["U: Turns out you were right about the KV cache."],
        ),
        ("follow_up", ["U: I'll benchmark the KV cache tomorrow."], ["U: I'll be there tomorrow."]),
        (
            "questioned_suggestion",
            ["U: Which engine?", "A: Use vLLM.", "U: Are you sure that handles our load?"],
            ["U: Which engine?", "A: Use vLLM.", "U: Thanks."],
        ),
        (
            "verified_suggestion",
            ["U: Which flag?", "A: Use --enable-prefix-caching.", "U: I tested it and latency fell."],
            ["U: Which flag?", "A: Use --enable-prefix-caching.", "U: I will look at that."],
        ),
        (
            "accepted_without_question",
            ["U: Give me the config", f"A: {LONG}", "U: Great, thanks!"],
            ["U: Give me the config", f"A: {LONG}", "U: Great, but why is the block size 16?"],
        ),
        (
            "accepted_without_question",
            ["U: Code?", "A: ```\nx = 1\n```", "U: ok"],
            ["U: Is it on?", "A: Yes.", "U: ok"],
        ),
        ("unanswered_question", ["U: What is the price of the H200?"], ["U: What is an H200?", "A: A GPU."]),
        (
            "unanswered_question",
            ["U: How many parameters does it have?", "A: That has not been publicly disclosed."],
            ["U: How many parameters does it have?", "A: Seventy billion."],
        ),
        (
            "familiar_concept",
            ["U: We deployed continuous batching last week."],
            ["U: We deployed continuous batching but I don't understand continuous batching."],
        ),
        (
            "research",
            ["U: I've been reading about state space models."],
            ["U: State space models exist."],
        ),
        (
            "project",
            ["U: Look at github.com/prakash/infer-bench today"],
            ["U: Look at the infer bench today"],
        ),
    ],
)
def test_rule_fires_and_does_not_overfire(kind, positive, negative):
    assert found(run(*positive), kind), f"{kind} should fire for {positive}"
    assert not found(run(*negative), kind), f"{kind} should not fire for {negative}"


@pytest.mark.parametrize(
    ("kind", "messages"),
    [
        ("delegated_task", ["U: Build failed with a linker error."]),
        ("delegated_task", ["U: Plan is to ship on Friday."]),
        ("delegated_task", ["U: Update: the server is up."]),
        ("idea", ["U: What if we run out of memory?"]),
        ("familiar_concept", ["U: I ran into a problem with vLLM."]),
        ("independent_insight", ["U: I noticed the server is slow."]),
        ("misunderstanding", ["U: I think CUDA is free.", "A: Actually, that's right."]),
        ("misunderstanding", ["U: So write me the CUDA kernel.", "A: Actually, here is a simpler way."]),
        ("familiar_concept", ["U: " + "We deployed paged attention in production. " * 80]),
    ],
)
def test_everyday_wording_is_not_a_finding(kind, messages):
    assert not found(run(*messages), kind), messages


def test_findings_cite_turns_and_name_the_rule():
    result = run("U: How does paged attention work?", "A: It stores the KV cache in blocks.")
    assert result.findings
    for finding in result.findings:
        assert finding["turn_idxs"] and finding["confidence"] in {"low", "medium", "high"}
        assert ":" in finding["basis"] and finding["basis"].split(":")[0]
        assert "[" not in finding["basis"]  # turns are shown from turn_idxs, numbered by the screen


def test_delegation_kinds():
    cases = {
        "Write a Python script that calls the API": "coding",
        "Fix this stack trace": "debugging",
        "Find the bug in my error log": "debugging",
        "Research the best vector databases": "research",
        "Plan the rollout for next week": "planning",
        "Give me a roadmap for the launch": "planning",
        "Draft an email to the investor": "writing",
        "Suggest a name": "research",
    }
    for text, kind in cases.items():
        assert analysis.classify_request(text) == kind, text
    for text in ("Explain the script", "Give me an example", "How do I fix it?", "The plan is fine"):
        assert analysis.classify_request(text) is None, text


def test_misunderstanding_needs_an_ai_correction():
    claim = "U: I think a bigger batch size always lowers latency."
    hit = found(run(claim, "A: Not quite. Larger batches raise throughput."), "misunderstanding")
    assert hit[0]["concept_slug"] == "batching" and hit[0]["turn_idxs"] == [0, 1]
    assert hit[0]["confidence"] == "high"
    assert not found(run(claim, "A: Yes, that's right."), "misunderstanding")
    # A plain question answered with "No" is not a misunderstanding.
    assert not found(run("U: Is CUDA open source?", "A: No, it is proprietary."), "misunderstanding")
    # The tag "right?" counts, and the claim is the sentence before it.
    tagged = run("U: The KV cache is stored on disk. Right?", "A: No, it sits in GPU memory.")
    assert found(tagged, "misunderstanding")[0]["concept_slug"] == "kv-cache"
    # A statement followed by a clear correction, without "I think".
    stated = run("U: Quantisation makes a model more accurate.", "A: That's not quite right: it loses some.")
    assert found(stated, "misunderstanding")[0]["confidence"] == "medium"


def new_slugs(*messages, **kwargs):
    return {f["concept_slug"]: f["confidence"] for f in found(run(*messages, **kwargs), "new_concept")}


def test_an_ai_explanation_never_makes_a_concept_familiar_or_owned():
    result = run(
        "U: Tell me about serving.", "A: We use paged attention, and you are using speculative decoding."
    )
    assert not found(result, "familiar_concept")
    mention = {f["concept_slug"]: f for f in found(result, "concept_mention")}
    assert mention["paged-attention"]["basis"].startswith("mention.ai")
    assert not found(result, "new_concept")  # a passing mention introduces nothing


@pytest.mark.parametrize(
    "answer",
    [
        "Paged attention is a way of storing the cache in blocks.",
        "Paged attention means the cache is stored in blocks.",
        "Paged attention refers to block storage of the cache.",
        "The engine relies on a technique called paged attention.",
        "This is known as paged attention.",
        "Paged attention works by splitting the cache into blocks.",
        "It relies on paged attention, which stores the cache in blocks.",
        "Paged attention stores the cache in fixed blocks.",
        "**Paged attention**: a way to store the cache.",
    ],
)
def test_a_concept_the_ai_explains_is_new_with_low_confidence(answer):
    assert new_slugs("U: How do I save memory?", f"A: {answer}") == {"paged-attention": "low"}


@pytest.mark.parametrize(
    "answer",
    [
        "Consider paged attention.",
        "With paged attention, a larger batch usually raises throughput.",
        "Turn on paged attention and cause preemption, which makes latency worse.",
        "Use a setup such as paged attention or a draft model.",
        "Is paged attention the right choice?",
        "Paged attention can help a lot here.",
    ],
)
def test_a_passing_mention_is_not_new(answer):
    result = run("U: How do I save memory?", f"A: {answer}")
    assert not found(result, "new_concept")
    mention = {f["concept_slug"]: f for f in found(result, "concept_mention")}
    assert mention["paged-attention"]["basis"].startswith("mention.ai")


@pytest.mark.parametrize(
    ("question", "asked"),
    [
        ("What is paged attention?", True),
        ("So what does paged attention mean", True),
        ("How does paged attention work?", True),
        ("Explain paged attention to me", True),
        ("Paged attention?", True),
        ("What is the paged attention block size we should use?", False),
        ("Does paged attention help us?", False),
    ],
)
def test_asking_what_it_is_makes_a_mention_new_with_medium_confidence(question, asked):
    result = new_slugs(
        "U: How do I save memory?", "A: Consider paged attention.", f"U: {question}", "A: Yes."
    )
    assert result == ({"paged-attention": "medium"} if asked else {})


def test_new_concept_needs_no_earlier_record_and_the_ai_speaking_first():
    explained = "A: Paged attention is a way of storing the cache in blocks."
    known = analysis.History(known_concepts={"paged-attention"})
    assert not new_slugs("U: Memory?", explained, history=known)
    assert not new_slugs("U: I use paged attention.", explained)
    assert not new_slugs("U: What is paged attention?", explained)  # you used it first
    both = new_slugs("U: Memory?", explained, "U: What is paged attention?")
    assert both == {"paged-attention": "medium"}


def test_core_maths_and_engineering_basics_are_only_new_when_you_ask():
    passing = "A: Entropy is a measure of surprise, and a database is a store of records."
    assert not new_slugs("U: Why?", passing)
    assert new_slugs("U: Why?", passing, "U: What is entropy?") == {"entropy": "medium"}


def test_repeated_questions_across_and_within_conversations():
    history = analysis.History(
        questions=[{"title": "Basics", "day": "2026-12-01", "text": "How does speculative decoding work?"}]
    )
    hit = found(
        run("U: How does speculative decoding work in vLLM?", "A: It drafts.", history=history),
        "repeated_question",
    )
    assert hit and "Basics" in hit[0]["basis"]
    assert not found(
        run("U: How does paged attention work in vLLM?", "A: Blocks.", history=history), "repeated_question"
    )
    again = run(
        "U: What is the acceptance rate?", "A: A share.", "U: What is an acceptance rate?", "A: A share."
    )
    assert found(again, "repeated_question")[0]["turn_idxs"] == [0, 2]
    assert found(again, "struggle")


def test_three_questions_on_one_concept_is_research():
    result = run(
        "U: How big is the KV cache?",
        "A: It depends.",
        "U: Can the KV cache be shared?",
        "A: Yes.",
        "U: Does the KV cache use HBM?",
        "A: Yes.",
    )
    assert found(result, "research")[0]["concept_slug"] == "kv-cache"


def test_known_project_is_matched_by_name_or_repo():
    history = analysis.History(projects=[{"id": "prj_1", "name": "Infer Bench", "repos": ["pk/infer-bench"]}])
    for message in ("U: Working on Infer Bench today", "U: see pk/infer-bench"):
        hit = found(run(message, history=history), "project")
        assert hit[0]["text"] == "Infer Bench" and "prj_1" in hit[0]["basis"]
    assert not found(run("U: inferbenchmarks are fun", history=history), "project")


def test_prompt_transfer_between_models_only():
    prompt = (
        "Summarise the trade offs between static batching and continuous batching for a small "
        "team that serves one model on one card"
    )
    history = analysis.History(
        prompts=[{"title": "Batching", "origin": "chatgpt", "model": None, "text": prompt}]
    )
    assert found(run(f"U: {prompt}", history=history, origin="claude"), "prompt_transfer")
    assert not found(run(f"U: {prompt}", history=history, origin="chatgpt"), "prompt_transfer")


def test_pasted_answer_is_not_the_owners_wording():
    answer = (
        "We recommend that you deploy paged attention with a block size of sixteen and watch the KV cache "
        "occupancy while you raise the number of concurrent sequences slowly over several hours of traffic"
    )
    history = analysis.History(answers=[{"title": "A", "origin": "chatgpt", "model": None, "text": answer}])
    result = run(f"U: {answer}", history=history, origin="claude")
    assert found(result, "prompt_transfer")[0]["basis"].startswith("transfer.answer")
    assert not found(result, "familiar_concept")
    assert all(f["basis"].startswith("mention.ai") for f in found(result, "concept_mention"))


def test_decision_after_a_suggestion_is_marked():
    after = run("U: Which engine?", "A: I recommend SGLang for this.", "U: I'll go with SGLang.")
    assert found(after, "decision")[0]["basis"].startswith("decision.after-suggestion")
    own = run("U: Which engine?", "A: There are several.", "U: I'll go with SGLang.")
    assert found(own, "decision")[0]["basis"].startswith("decision.own")


def test_problems_and_solutions_and_code_is_ignored():
    result = run("U: My vLLM server crashes with out of memory.", "A: Lower it.", "U: That fixed it.")
    assert result.problems[0]["solved"] and "vllm" in result.problems[0]["concepts"]
    assert not run("U: Explain what an error budget is.").problems
    assert not found(run("U: Here:\n```\n# I've decided to go with X\n```"), "decision")


def test_unknown_speaker_text_is_not_attributed_to_the_owner():
    result = run("?: I deployed speculative decoding and I decided to use vLLM.")
    assert not found(result, "familiar_concept") and not found(result, "decision")
    assert all(f["basis"].startswith("mention.ai") for f in found(result, "concept_mention"))


def test_sample_fixture_findings():
    (earlier,), _ = parsers.parse((FIXTURES / "earlier_chat.txt").read_text(), [])
    first = analysis.analyse(earlier.turns, analysis.History())
    history = analysis.History(
        questions=[
            {"title": earlier.title, "day": "2026-12-28", "text": f["text"]} for f in found(first, "question")
        ],
        known_concepts=set(first.concepts),
    )
    (conversation,), _ = parsers.parse((FIXTURES / "sample_chat.txt").read_text(), [])
    result = analysis.analyse(conversation.turns, history, origin=conversation.origin)
    assert result.subject == "inference"
    assert [f["concept_slug"] for f in found(result, "misunderstanding")] == ["batching"]
    assert [f["delegation"] for f in found(result, "delegated_task")] == ["coding"]
    assert [f["concept_slug"] for f in found(result, "repeated_question")] == ["speculative-decoding"]
    assert found(result, "accepted_without_question") and found(result, "decision")
    assert found(result, "follow_up")
    # Only the acceptance rule qualifies: the AI explains it. Everything else is a passing mention.
    assert [f["concept_slug"] for f in found(result, "new_concept")] == ["speculative-acceptance-algorithm"]
    alone = analysis.analyse(conversation.turns, analysis.History(), origin=conversation.origin)
    assert [f["concept_slug"] for f in found(alone, "new_concept")] == ["speculative-acceptance-algorithm"]
