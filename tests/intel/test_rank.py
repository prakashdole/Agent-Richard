"""Each ranking factor and the ordering, with a hand-built profile."""

import pytest

from server import clock
from server.intel import rank
from server.settings_store import DEFAULT_WEIGHTS, FACTORS

NOW = clock.parse("2026-12-31T06:30:00Z")
PROFILE = {
    "concept_weights": {"kv-cache": 0.9, "speculative-decoding": 0.5},
    "followed_topics": ["quantisation"],
    "project_technologies": [{"name": "vLLM", "project": "L40S serving"}],
    "experiment_gpus": ["L40S"],
    "experiment_engines": ["SGLang"],
    "experiment_models": [],
    "used_models": ["Qwen9 7B"],
    "used_providers": ["DeepInfra"],
    "open_question_concepts": ["paged-attention"],
    "problem_concepts": [],
    "watched_companies": ["qwen"],
    "interests": ["GPU inference"],
    "startup_focus": ["cost per token"],
}


def dev(**kwargs) -> dict:
    base = {
        "kind": "inference", "subkinds": [], "evidence": "author_report", "title": "A release", "summary": "",
        "concepts": [], "companies": [], "engines": [], "gpus": [], "model_names": [], "independent_count": 0,
        "replication_count": 0, "popularity": {}, "official": True, "published_at": "2026-12-31T01:00:00Z",
        "first_seen_at": "2026-12-31T02:00:00Z",
    }  # fmt: skip
    return {**base, **kwargs}


def value(name: str, development: dict, profile: dict = PROFILE) -> float:
    return rank.factors(development, profile, NOW)[name]["value"]


def test_every_factor_is_present_bounded_and_explained():
    values = rank.factors(dev(), {}, NOW)
    assert set(values) == set(FACTORS)
    for factor in values.values():
        assert 0 <= factor["value"] <= 1 and factor["reasons"]
    assert [f["name"] for f in rank.as_list(values)] == list(FACTORS)


def test_personal_relevance_names_its_inputs():
    result = rank.personal_relevance(dev(title="vLLM 1.0 released", engines=["vLLM"]), PROFILE)
    assert result["reasons"][0] == "Matches your project 'L40S serving' (vLLM)"
    nothing = rank.personal_relevance(dev(title="Poetry generator"), PROFILE)
    assert nothing == {"value": 0.0, "reasons": ["No link to your recorded interests or work"]}
    used = rank.personal_relevance(dev(title="Qwen9 7B update", model_names=["Qwen9 7B"]), PROFILE)
    assert "a model you use" in used["reasons"][0]
    topics = rank.personal_relevance(dev(concepts=["quantisation", "paged-attention", "kv-cache"]), PROFILE)
    assert any("You follow quantisation" in r for r in topics["reasons"])
    assert topics["value"] > rank.personal_relevance(dev(concepts=["quantisation"]), PROFILE)["value"]


def test_personal_relevance_is_pure():
    development = dev(title="SGLang on L40S", engines=["SGLang"], gpus=["L40S"])
    assert rank.personal_relevance(development, PROFILE) == rank.personal_relevance(development, PROFILE)
    assert rank.personal_relevance(development, {})["value"] == 0


def test_short_names_do_not_match_inside_words():
    profile = {"project_technologies": ["Go", "R"]}
    assert rank.personal_relevance(dev(title="Google ships a router"), profile)["value"] == 0


def test_popularity_and_coverage_raise_importance_never_credibility():
    plain = dev()
    popular = dev(popularity={"hn_points": 900}, independent_count=3)
    assert value("global_importance", popular) > value("global_importance", plain)
    assert value("credibility", popular) == value("credibility", plain)
    reasons = rank.global_importance(popular)["reasons"]
    assert "Covered by 4 independent sources" in reasons and "900 points on Hacker News" in reasons


@pytest.mark.parametrize(
    ("evidence", "watched"),
    [("independent_test", False), ("author_report", False), ("demo_only", True), ("unverified", True),
     ("disputed", True), ("rumour", True)],
)  # fmt: skip
def test_credibility_below_half_is_watch_only(evidence, watched):
    assert rank.watch_only(rank.factors(dev(evidence=evidence), {}, NOW)) is watched


def test_novelty_usefulness_significance_business_urgency():
    old = dev(published_at="2026-10-01T00:00:00Z")
    assert value("novelty", dev(kind="paper")) > value("novelty", dict(old, kind="paper"))
    assert value("novelty", dev(subkinds=["release"])) < value("novelty", dev())
    assert value("practical_usefulness", dev(subkinds=["open_weight"])) > value(
        "practical_usefulness", dev(kind="paper")
    )
    assert value("practical_usefulness", dev(evidence="rumour")) < 0.1
    assert value("technical_significance", dev(subkinds=["kernel", "kv_cache"])) > value(
        "technical_significance", dev()
    )
    priced = dev(kind="pricing", title="Lower cost per token")
    assert value("business_relevance", priced) > value("business_relevance", dev(kind="paper"))
    assert any("cost per token" in r for r in rank.business_relevance(priced, PROFILE)["reasons"])
    assert value("urgency", dev(subkinds=["deprecation"])) > value("urgency", dev())
    assert value("urgency", old) == pytest.approx(0.1)
    assert value("urgency", dev(subkinds=["rumour"])) == pytest.approx(0.1)


def test_global_and_personal_scores_differ_and_order_sensibly():
    famous = dev(
        kind="model_release", title="A frontier model", popularity={"hn_points": 900}, companies=["openai"],
        independent_count=3,
    )  # fmt: skip
    mine = dev(title="vLLM kv cache fix on L40S", engines=["vLLM"], gpus=["L40S"], concepts=["kv-cache"],
               official=False)  # fmt: skip
    famous_global, famous_personal = rank.scores(rank.factors(famous, PROFILE, NOW), DEFAULT_WEIGHTS)
    mine_global, mine_personal = rank.scores(rank.factors(mine, PROFILE, NOW), DEFAULT_WEIGHTS)
    assert famous_global > mine_global
    assert mine_personal > famous_personal
    assert rank.level(mine_personal) == "high" and rank.level(famous_global) == "high"


def test_weights_change_the_order_and_zero_weights_score_nothing():
    values = rank.factors(dev(popularity={"hn_points": 900}), PROFILE, NOW)
    only_credibility = dict.fromkeys(FACTORS, 0) | {"credibility": 1}
    assert rank.scores(values, only_credibility) == (70, 70)
    assert rank.scores(values, dict.fromkeys(FACTORS, 0)) == (0, 0)


def test_breaking_needs_importance_freshness_and_credibility():
    values = rank.factors(dev(), {}, NOW)
    assert rank.is_breaking(90, values, dev(), NOW)
    assert not rank.is_breaking(50, values, dev(), NOW)
    assert not rank.is_breaking(90, values, dev(published_at="2026-12-20T00:00:00Z"), NOW)
    rumour = dev(evidence="rumour")
    assert not rank.is_breaking(90, rank.factors(rumour, {}, NOW), rumour, NOW)


def test_top_reasons_are_at_most_two_and_personal_first():
    values = rank.factors(dev(title="vLLM", engines=["vLLM"], popularity={"hn_points": 400}), PROFILE, NOW)
    reasons = rank.top_reasons(values)
    assert len(reasons) == 2 and reasons[0].startswith("Matches your project")
