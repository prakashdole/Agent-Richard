"""Every adapter parses its recorded payload offline."""

import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest

from server import clock, net
from server.intel.adapters import (
    Context,
    SourceError,
    arxiv,
    azure,
    epoch,
    feeds,
    github,
    hackernews,
    huggingface,
    openrouter,
    reddit,
    x,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "intel"
NOW = clock.parse("2026-12-31T06:30:00Z")


def raw(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def data(name: str):
    return json.loads(raw(name))


def test_arxiv_takes_new_papers_with_abstracts():
    items = arxiv.parse_arxiv(raw("arxiv_rss.xml"))
    assert items
    first = items[0]
    assert first.item_type == "paper" and first.url.startswith("https://arxiv.org/abs/")
    assert first.native_id == first.url.rsplit("/", 1)[-1]
    assert not first.summary.startswith("arXiv:") and len(first.summary) > 100
    assert first.raw["authors"] and first.published_at.endswith("Z")


def test_arxiv_skips_replacements():
    body = raw("arxiv_rss.xml").replace(b"Announce Type: new", b"Announce Type: replace")
    body = body.replace(b"Announce Type: cross", b"Announce Type: replace-cross")
    assert arxiv.parse_arxiv(body) == []


@pytest.mark.parametrize("name", ["rss_openai.xml", "atom_nvidia.xml"])
def test_company_feeds(name):
    items = feeds.parse_feed(
        raw(name), now=NOW, platform="company", item_type="announcement", max_age_days=400
    )
    assert items and all(i.url.startswith("https://") and i.title for i in items)
    assert all("<" not in (i.summary or "") for i in items)
    assert [i.published_at for i in items] == sorted((i.published_at for i in items), reverse=True)


def test_feed_rejects_dtd_and_junk():
    bomb = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel/></rss>'
    for body in (bomb, b"not xml", b"<html></html>"):
        with pytest.raises(SourceError) as error:
            feeds.entries(body)
        assert error.value.code == "format" and not error.value.retryable


def test_daily_papers():
    items = huggingface.parse_daily_papers(data("hf_daily_papers.json"))
    assert len(items) == 3 and items[0].url.startswith("https://arxiv.org/abs/")
    assert items[0].engagement["hf_upvotes"] is not None and "code_url" in items[0].raw


def test_hub_models_skip_requantised_copies():
    items = huggingface.parse_models(data("hf_models.json"), now=NOW, max_age_days=60)
    ids = [i.native_id for i in items]
    assert "Qwen/Qwen4-35B-A3B" in ids and "Qwen/Qwen4-35B-A3B-FP8" not in ids
    base = next(i for i in items if i.native_id == "Qwen/Qwen4-35B-A3B")
    assert base.raw["params_total"] > 5e10 and base.raw["license"] == "apache-2.0"
    assert "moe" in base.raw["model_type"]
    assert huggingface.parse_models(data("hf_models.json"), now=NOW, max_age_days=1) == []


def test_openrouter_prices_are_per_million_tokens():
    batch = openrouter.parse_models(data("openrouter_models.json"), now=NOW)
    first = data("openrouter_models.json")["data"][0]
    price = next(p for p in batch.prices if p["listing_id"] == first["id"] and p["kind"] == "input")
    assert price["price"] == pytest.approx(float(first["pricing"]["prompt"]) * 1e6)
    assert price["source_name"] == "OpenRouter listing" and price["unit"] == "per_1m_tokens"
    assert batch.bench_models[0]["context_length"] == first["context_length"]
    assert all(openrouter.per_million(v) is None for v in ("0", "-1", None, "free"))
    with pytest.raises(SourceError):
        openrouter.parse_models({"data": []}, now=NOW)


def test_openrouter_endpoints_keep_the_cheapest_offer_per_provider():
    rows = openrouter.parse_endpoints(data("openrouter_endpoints.json"), now=NOW)
    assert rows and all("(via OpenRouter)" in r["provider"] for r in rows)
    assert len({(r["provider"], r["kind"]) for r in rows}) == len(rows)


def test_github_releases_extract_inference_highlights():
    batch = github.parse_releases(
        data("github_releases.json"), "vllm-project/vllm", now=NOW, max_age_days=400
    )
    assert len(batch.releases) == 2 and batch.items[0].item_type == "release"
    assert batch.items[0].title.startswith("vllm v")
    notes = (
        "## Highlights\n* Add EAGLE-3 speculative decoding by @someone in #12\n* Fix typo in docs\n"
        "* New CUDA kernel for KV cache transfer\n"
    )
    assert github.highlights(notes) == [
        "Add EAGLE-3 speculative decoding",
        "New CUDA kernel for KV cache transfer",
    ]
    quiet = github.parse_releases(
        [{"tag_name": "b1", "html_url": "https://github.com/ggml-org/llama.cpp/releases/tag/b1",
          "published_at": "2026-12-30T00:00:00Z", "body": "typo"}],
        "ggml-org/llama.cpp", now=NOW, only_highlighted=True,
    )  # fmt: skip
    assert quiet.releases and not quiet.items


def test_github_search_becomes_repo_records():
    batch = github.parse_search(data("github_search.json"), min_item_stars=1)
    assert batch.repos and batch.repos[0]["id"].count("/") == 1
    assert batch.items[0].item_type == "repo" and batch.items[0].url == batch.repos[0]["url"]
    assert github.parse_search(data("github_search.json"), min_item_stars=None).items == []


def test_hacker_news_keeps_ai_stories_and_their_targets():
    payload = data("hn_search.json")
    payload["hits"].append({"objectID": "1", "title": "A new sourdough recipe", "points": 900})
    payload["hits"].append(
        {"objectID": "2", "title": "LLM agents in practice", "url": "https://example.org/a?utm_medium=x"}
    )
    items = hackernews.parse_hits(payload)
    assert all("sourdough" not in i.title for i in items)
    last = items[-1]
    assert last.url == "https://news.ycombinator.com/item?id=2"
    assert last.raw["target"] == "https://example.org/a" and last.platform == "hackernews"


def test_reddit_listing_filters_and_never_keeps_excluded_links():
    items = reddit.parse_listing(data("reddit_listing.json"))
    assert [i.native_id for i in items] == ["a1", "a4"]
    assert items[0].raw["target"] == "https://github.com/vllm-project/vllm/pull/1"
    assert items[1].raw["target"] is None


def test_x_search():
    items = x.parse_search(data("x_search.json"))
    assert [i.url for i in items] == ["https://x.com/i/status/100001"]
    assert items[0].engagement["x_likes"] == 12


@pytest.mark.parametrize("adapter", [reddit, x])
def test_unconfigured_social_sources_say_so_without_calling(adapter):
    context = Context(source={"url": ""}, config={}, now=NOW)
    with pytest.raises(SourceError) as error:
        adapter.fetch(context)
    assert error.value.code == "not_configured" and context.requests == 0


def test_azure_prices_are_per_gpu_and_cheapest_region():
    rows = azure.parse_prices(data("azure_prices.json"), now=NOW)
    on_demand = next(r for r in rows if r["gpu"] == "H100" and r["provider"] == "Azure on-demand")
    assert on_demand["price"] == pytest.approx(98.32 / 8)
    assert "VM price ÷ 8" in on_demand["source_name"] and on_demand["kind"] == "gpu_hour"
    assert any(r["provider"] == "Azure spot" for r in rows)


def test_epoch_imports_only_attributable_rows():
    batch = epoch.parse_zip(raw("epoch_benchmarks.zip"), now=NOW)
    by_benchmark = {r["benchmark_id"] for r in batch.results}
    assert "gpqa" in by_benchmark and "terminal-bench" in by_benchmark
    assert "hle" not in by_benchmark  # no per-row source, so the reporter is unknown
    assert all(r["source_url"].startswith("https://") and r["reported_by"] for r in batch.results)
    assert not [r for r in batch.results if r["benchmark_id"] == "mmlu"]  # fixture rows predate 2025
    gpqa = next(r for r in batch.results if r["benchmark_id"] == "gpqa")
    assert 0 <= gpqa["score"] <= 100 and gpqa["reported_by"] == "independent"
    assert epoch.split_version("gpt-5.5_xhigh") == ("gpt-5.5", "xhigh")
    assert epoch.split_version("model_unknown") == ("model", None)
    with pytest.raises(SourceError):
        epoch.parse_zip(b"not a zip", now=NOW)


def test_http_statuses_become_honest_errors(monkeypatch):
    monkeypatch.setenv("RICHARD_OFFLINE", "0")
    context = Context(source={}, config={}, now=NOW)
    cases = {
        429: ("rate_limited", True, {"retry-after": "120"}, 120),
        403: ("rate_limited", True, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "60"}, 60),
        503: ("server_error", True, {}, None),
        404: ("http_error", False, {}, None),
    }
    for status, (code, retryable, headers, after) in cases.items():
        monkeypatch.setattr(
            net,
            "_transport",
            httpx.MockTransport(lambda r, s=status, h=headers: httpx.Response(s, headers=h)),
        )
        with pytest.raises(SourceError) as error:
            context.get("https://api.github.com/x")
        assert (error.value.code, error.value.retryable, error.value.retry_after) == (code, retryable, after)
    assert context.requests == len(cases)


def test_epoch_mmlu_takes_crfm_rows_only():
    rows = (
        "Model version,EM,Release date,Organization,Name,Shots,Source,Source link,id\n"
        "model-a,0.8,2025-03-01,Org,Model A,5,Stanford CRFM Leaderboard,https://crfm.stanford.edu/x,1\n"
        "model-b,0.9,2025-03-01,Org,Model B,5,Model B Technical Report,https://arxiv.org/abs/2501.00001,2\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mmlu_external.csv", rows)
    (result,) = epoch.parse_zip(buffer.getvalue(), now=NOW).results
    assert result["score"] == 80 and result["reported_by"] == "independent"
    assert result["source_name"].startswith("Stanford CRFM Leaderboard, via Epoch AI")
    assert result["config"]["prompt_strategy"] == "5-shot"
