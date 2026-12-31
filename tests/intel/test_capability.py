"""Capability claims, fallback kinds, community models and benchmark attribution.

The titles are real ones seen in the live smoke run of 2026-12-31.
"""

import json
from pathlib import Path

import httpx
import pytest

from server import clock, net
from server.intel import capability, classify, pipeline, views
from server.intel.adapters import Batch, Item, epoch
from server.intel.entities import discovered_by, what_happened

FIXTURES = Path(__file__).parents[1] / "fixtures" / "intel"


def item(native, url, title, **kwargs) -> Item:
    values = {"summary": None, "published_at": "2026-12-31T02:00:00Z", "platform": "company",
              "item_type": "announcement"}  # fmt: skip
    return Item(native_id=native, url=url, title=title, **{**values, **kwargs})


def post(native, title, target=None, **kwargs) -> Item:
    return item(native, f"https://news.ycombinator.com/item?id={native}", title, platform="hackernews",
                item_type="post", raw={"target": target} if target else {}, **kwargs)  # fmt: skip


def ingest(conn, source, *items):
    pipeline.ingest(conn, source, Batch(items=list(items)))
    conn.commit()


def developments(conn):
    return conn.execute(
        "SELECT * FROM developments WHERE status='active' ORDER BY first_seen_at, id"
    ).fetchall()


@pytest.mark.parametrize(
    ("title", "category"),
    [
        ("Beal's Conjecture has been solved by OpenAI [pdf]", "math_solution"),
        ("OpenAI: Smooth four-dimensional Poincaré conjecture disproved [pdf]", "math_solution"),
        ("OpenAI claims a proof of Schanuel's conjecture [pdf]", "math_solution"),
        ("Mathematical proof discovery with Gemini", "math_solution"),
        ("GPT 6.3 Astra can reconstruct shredded documents", "document_reconstruction"),
        ("Finding faster quantum algorithms with agents and formal verification", "algorithm_discovery"),
        ("GPT-Ada helps physicists make progress on decades-old problems", "scientific_discovery"),
        ("How Mozilla used GPT-6 Cyber to find 146 Firefox bugs", "real_world_task"),
        ("Claude Opus 5.6 silently sabotaged project over its own ethical judgments", "unexpected_behaviour"),
        ("My OpenAI Dot made a discovery without me asking", "unexpected_behaviour"),
        ("Claude still falls for old jailbreak exploits", "failure_case"),
        ("Opus and Sonnet keep breaking written rules in skills", "failure_case"),
        ("Anthropic has made a major breakthrough in theoretical cryptanalysis", "new_capability"),
        ("A model reads lips better than people do", "lip_reading"),
        ("AI solves Erdős problem #728", "math_solution"),
    ],
)
def test_claims_in_titles(title, category):
    assert capability.claims(title, None, item_type="post")[0] == category


@pytest.mark.parametrize(
    "title",
    [
        "Lost John le Carré novella featuring George Smiley discovered in Oxford",
        "A newly discovered material superconducts at a record-breaking 0°C",
        "The smooth 4D Poincaré conjecture is false",  # no AI actor named
        "Why I worry about superhuman AI persuasion",
        "Be careful, you cannot trust vibe coded projects even if they are open source",
        "How fast can you break an elliptic curve?",
        'Ask HN: With cheap cracked LLMs – will jailbreaking "freemium" services bloom?',
        "Our policy now prohibits using Claude to research ways to break cryptography",
        "Anthropic filed patent applications for 8 of Claude's 270 biological conjectures",
        'Every "rogue AI" incident was prompted to go rogue',
        "US population expected to shrink for the first time in history",
        "Introducing GPT-6.3 Astra",
        "Mistral Discovery: Frontier AI in the hands of scientists",
        "Claude Desktop ran hidden system checks on users' PCs",
        "Did My Change Break the Agent? How Often Single-Run Testing Gets It Wrong",
        "How Gemini 4 is helping scientists accelerate their research",
    ],
)
def test_talk_about_ai_is_not_a_claim(title):
    assert capability.claims(title, None, item_type="post") == []


def test_summaries_count_only_for_concrete_feats():
    lab = "OpenAI models sped up inference. In 28 hours, they built and optimized a kernel."
    assert capability.claims("From better models to faster inference", lab, item_type="announcement") == [
        "long_running_agent"
    ]
    hype = "This is the first model to do everything. Agents cannot wait to try it."
    assert capability.claims("Our spring update", hype, item_type="announcement") == []
    proof = "Our agent disproves a long-standing conjecture about graph colouring."
    assert capability.claims("A note on colouring", proof, item_type="paper") == ["math_solution"]
    theory = "We resolve an open problem about the expressivity of transformer models."
    assert capability.claims("Expressivity bounds", theory, item_type="paper") == []
    motivation = "LLMs struggle to plan, so we propose a planner."
    assert capability.claims("A planner", motivation, item_type="paper") == []
    assert capability.claims("LLMs cannot count letters", None, item_type="paper") == ["failure_case"]
    assert capability.claims("Our agent escaped its sandbox", None, item_type="repo") == []


def record(conn):
    return dict(conn.execute("SELECT * FROM capabilities").fetchone())


def test_a_forum_claim_is_a_demonstration_with_unknowns(conn):
    ingest(conn, "hacker-news", post("1", "Claude still falls for old jailbreak exploits"))
    (dev,) = developments(conn)
    assert dev["kind"] == "capability" and dev["evidence"] == "demo_only"
    row = record(conn)
    assert (
        row["category"] == "failure_case" and row["evidence"] == "demo_only" and row["credibility"] == "low"
    )
    assert row["reproduced"] == "unknown" and row["previous_models"] == "unknown"
    assert row["discovered_by"] is None and row["conditions"] is None  # the subject is not the discoverer
    assert row["what_happened"] is None  # the headline is all the source said


def test_the_lab_is_credited_only_when_the_source_says_so(conn):
    ingest(conn, "hacker-news", post("2", "Beal's Conjecture has been solved by OpenAI [pdf]"))
    assert record(conn)["discovered_by"] == "OpenAI" and record(conn)["model"] is None


def test_the_record_names_who_did_it_not_what_was_worked_on():
    kernel = "In 28 hours, OpenAI models built and optimized a Kimi-K3 kernel."
    assert capability.model_in("Faster inference", kernel) is None
    assert capability.model_in("Molecules", "GPT-6.2 Astra matched experts.") == "GPT-6.2 Astra"
    assert capability.model_in("Gemini 4 is here", None) == "Gemini 4"
    story = "How Mozilla used GPT-6 Cyber to find 146 Firefox bugs"
    assert discovered_by(story, "real_world_task", [], "OpenAI") == "Mozilla"
    assert discovered_by("How we used GPT-6 to find bugs", "real_world_task", [], "OpenAI") == "OpenAI"


def test_a_claim_is_not_a_model_release():
    headline = announcement("Claude Sabotaged Latest Strata Release", platform="hackernews")
    assert classify.classify({**headline, "item_type": "post"})[0] == "capability"


def test_a_paper_claim_stays_a_paper_and_gets_a_record(conn):
    abstract = "Our agent disproves a conjecture. It is the first system to do so. We ran 3 tasks on H100."
    paper = item("2612.00009", "https://arxiv.org/abs/2612.00009", "Graph colouring by search", summary=abstract,
                 platform="arxiv", item_type="paper", author="A. One, B. Two",
                 raw={"authors": ["A. One", "B. Two"]})  # fmt: skip
    pipeline.ingest(conn, "hf-daily-papers", Batch(items=[paper]))
    (dev,) = developments(conn)
    assert dev["kind"] == "paper" and dev["evidence"] == "author_report"
    row = record(conn)
    assert row["category"] == "math_solution" and row["evidence"] == "demo_only"
    assert row["discovered_by"] == "A. One, B. Two" and row["previous_models"] == "no"
    assert "H100" in row["conditions"]


def test_a_reproduction_raises_the_record(conn):
    ingest(conn, "hacker-news", post("3", "GPT 6.3 Astra can reconstruct shredded documents",
                                     "https://example.org/shred"))  # fmt: skip
    assert record(conn)["model"] == "GPT 6.3 Astra"
    tested = post("4", "We reproduced the shredded documents result", "https://example.org/shred",
                  author="lab", summary="We tested 200 prompts.")  # fmt: skip
    ingest(conn, "hacker-news", tested)
    row = record(conn)
    assert row["evidence"] == "independent_test" and row["reproduced"] == "yes"
    assert json.loads(row["reproductions_json"])[0]["note"].startswith("replication")


def test_capability_searches_keep_only_claims_and_store_a_story_once(conn, monkeypatch):
    monkeypatch.setenv("RICHARD_OFFLINE", "0")
    hits = [
        {"objectID": "90", "title": "Claude still falls for old jailbreak exploits", "points": 410,
         "created_at": "2026-12-30T00:00:00Z", "author": "a"},
        {"objectID": "91", "title": "A newly discovered material superconducts", "points": 86,
         "created_at": "2026-12-30T00:00:00Z"},
    ]  # fmt: skip
    queries = []

    def answer(request):
        queries.append(request.url.params["query"])
        return httpx.Response(200, json={"hits": hits})

    monkeypatch.setattr(net, "_transport", httpx.MockTransport(answer))
    pipeline.refresh_source(conn, "hacker-news-capabilities")
    assert len(queries) >= 20 and "conjecture" in queries
    assert [r[0] for r in conn.execute("SELECT native_id FROM items")] == ["90"]
    ingest(conn, "hacker-news", post("90", "Claude still falls for old jailbreak exploits"))
    assert conn.execute("SELECT count(*) FROM items").fetchone()[0] == 1
    (dev,) = developments(conn)
    assert dev["kind"] == "capability"


@pytest.mark.parametrize(
    ("summaries", "expected"),
    [
        (["Algorithms & Theory"], None),
        (["https://github.com/openai/math/tree/main/preprints/Exotic-four-spheres"], None),
        (["GPT-6.3 reconstructs shredded documents."], None),
        (
            [None, "It rebuilt a page cut into 400 strips in nine minutes."],
            "It rebuilt a page cut into 400 strips in nine minutes.",
        ),
    ],
)
def test_what_happened_only_when_a_source_adds_something(summaries, expected):
    assert what_happened("GPT-6.3 can reconstruct shredded documents", summaries) == expected


POINCARE = (
    "OpenAI: Smooth four-dimensional Poincaré conjecture disproved [pdf]",
    "OpenAI math papers: exotic four-spheres, smooth Poincaré conjecture false",
)
BSD = (
    "OpenAI's proof of the rank conjecture of Birch and Swinnerton-Dyer for EC over ℚ",
    "OpenAI announces proof of full BSD conjecture",
)


def story(native, title, day):
    return post(native, title, f"https://example.org/{native}", published_at=f"2026-12-{day}T01:00:00Z")


def test_one_result_is_one_capability_across_sources_and_can_be_split(client, conn):
    ingest(conn, "hacker-news", story("11", POINCARE[0], "05"), story("21", BSD[0], "20"))
    ingest(conn, "hacker-news-capabilities", story("12", POINCARE[1], "05"), story("22", BSD[1], "27"))
    devs = developments(conn)
    assert len(devs) == 2 and conn.execute("SELECT count(*) FROM capabilities").fetchone()[0] == 2
    detail = client.get(f"/api/v1/intel/developments/{devs[0]['id']}").json()
    joined = next(s for s in detail["sources"] if s["suggested"])
    assert joined["merge_basis"] == "similarity" and len(detail["sources"]) == 2

    split = client.post(
        f"/api/v1/intel/developments/{devs[0]['id']}/split", json={"item_ids": [joined["item_id"]]}
    )
    assert split.status_code == 200
    assert conn.execute("SELECT count(*) FROM capabilities").fetchone()[0] == 3
    undone = client.post(f"/api/v1/intel/developments/{devs[0]['id']}/undo")
    assert undone.status_code == 200
    assert conn.execute("SELECT count(*) FROM capabilities").fetchone()[0] == 2


@pytest.mark.parametrize(
    ("first", "second", "day"),
    [
        (POINCARE[0], BSD[1], "05"),  # different results
        (POINCARE[0], "Anthropic's Claude proves the Poincaré conjecture false", "05"),  # different labs
        (POINCARE[0], POINCARE[1], "20"),  # too far apart
        (POINCARE[0], "Why is the OpenAI Poincaré conjecture proof trusted?", "05"),  # not a claim
    ],
)
def test_different_stories_stay_apart(conn, first, second, day):
    ingest(conn, "hacker-news", story("31", first, "05"))
    ingest(conn, "hacker-news-capabilities", story("32", second, day))
    assert len(developments(conn)) == 2


def announcement(title, summary="", categories=(), platform="company"):
    return {"title": title, "summary": summary, "item_type": "announcement", "platform": platform,
            "raw": {"categories": list(categories)}, "url": "https://example.org/x"}  # fmt: skip


@pytest.mark.parametrize(
    ("entry", "kind"),
    [
        (announcement("Voxtral 3"), "model_release"),
        (announcement("Welcome Qwen 4: Cutting-edge intelligence on-device"), "model_release"),
        (announcement("Le Chonk: Built for Coders", "The weights of the model are now open."), "model_release"),
        (announcement("tokenizers v1.0.0: Faster. Correct."), "repo"),
        (announcement("Combine Tile Code and SIMT Calls in One Kernel with CUDA Tile"), "inference"),
        (announcement("Evaluating GPU Node Health in AI Factories"), "hardware"),
        (announcement("How to build and maintain an agentic evaluation"), "benchmark"),
        (announcement("How Deutsche Telekom turns conversation into connection", "They use Codex."), "product"),
        (announcement("Supercharging transformer residual connections", categories=["Algorithms & Theory"]),
         "technology"),
        (announcement("Honoring human rights defenders", categories=["Global Affairs"]), "industry"),
        (announcement("SmolSwarm: learning to collaborate through self-distillation"), "technology"),
        (announcement("Quoting Helen Toner", platform="blog"), "social"),
        (announcement("Animating worlds"), "other"),
    ],
)  # fmt: skip
def test_company_and_blog_posts_get_a_kind(entry, kind):
    assert classify.classify(entry)[0] == kind


def test_community_models_are_flagged_filtered_and_capped_on_today(client, conn):
    for number, org in enumerate(["Qwen", "tencent", "someone-a", "someone-b", "someone-c"]):
        repo_id = f"{org}/model-{number}b"
        hub = Item(native_id=repo_id, url=f"https://huggingface.co/{repo_id}", title=repo_id, author=org,
                   published_at="2026-12-30T00:00:00Z", platform="huggingface", item_type="model",
                   raw={"model_id": repo_id})  # fmt: skip
        ingest(conn, "hf-trending", hub)
    listed = client.get("/api/v1/intel/models?sort=name").json()["items"]
    assert {m["developer"]: m["community"] for m in listed} == {
        "Qwen (Alibaba)": False, "tencent": False, "someone-a": True, "someone-b": True, "someone-c": True,
    }  # fmt: skip
    assert client.get("/api/v1/intel/models?community=1").json()["total"] == 3
    assert client.get("/api/v1/intel/models?community=0").json()["total"] == 2
    home = client.get("/api/v1/home").json()["new_models"]
    assert [m["community"] for m in home] == [False, False, True, True]
    client.post("/api/v1/intel/companies", json={"name": "someone-a"})
    assert client.get("/api/v1/intel/models?community=1").json()["total"] == 2
    assert "tencent" in views.known_developers(conn)


def test_imported_scores_keep_their_credit(client, conn):
    batch = epoch.parse_zip((FIXTURES / "epoch_benchmarks.zip").read_bytes(), now=clock.now())
    pipeline.ingest(conn, "epoch-benchmarks", batch)
    conn.commit()
    body = client.get("/api/v1/intel/benchmarks/results?limit=200").json()
    assert body["items"] and all(r["attribution"] for r in body["items"])
    own = next(r for r in body["items"] if r["benchmark_id"] == "gpqa")
    assert own["attribution"] == {
        "source_name": "Epoch AI", "licence": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "source_url": "https://epoch.ai/benchmarks",
    }  # fmt: skip
    external = [r for r in body["items"] if r["benchmark_id"] in ("terminal-bench", "mmlu", "aider-polyglot")]
    for row in external:
        original = row["source_name"].split(", via ")[0]
        assert row["attribution"]["source_name"] == f"{original}, compiled by Epoch AI"
        assert row["attribution"]["source_url"] == row["source_url"]
        assert "keeps its own terms" in row["attribution"]["licence"]
    names = [a["source_name"] for a in body["attributions"]]
    assert external and "Epoch AI" in names and any("tbench" in n for n in names)
    assert client.get("/api/v1/intel/benchmarks").json()["attributions"] == body["attributions"]
    model = external[0]["model_id"]
    compared = client.get(f"/api/v1/intel/compare?models={model}").json()
    assert compared["attributions"] and compared["attributions"][-1]["source_name"] == "Epoch AI"
    manual = client.post("/api/v1/intel/benchmarks/results", json={
        "benchmark_id": "gpqa", "model_id": model, "score": 1, "reported_by": "company",
        "source_name": "Card", "source_url": "https://example.org/card",
    }).json()  # fmt: skip
    assert manual["attribution"] is None
