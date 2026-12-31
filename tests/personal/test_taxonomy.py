import re
import time

import pytest

from server import taxonomy

CONCEPTS = {c["slug"]: c for c in taxonomy.concepts()}

# SPEC §2.4 emerging technologies, each as the wording a reader would see.
EMERGING = {
    "JEPA": "jepa",
    "World models": "world-models",
    "Diffusion language models": "diffusion-language-models",
    "State-space models": "state-space-models",
    "Test-time training": "test-time-training",
    "Recursive architectures": "recursive-architectures",
    "Continuous learning": "continual-learning",
    "Long-term agent memory": "agent-memory",
    "Alternative attention mechanisms": "alternative-attention",
    "Neural architecture innovations": "neural-architecture-innovation",
    "New quantisation techniques": "new-quantisation-methods",
    "Speculative decoding methods": "speculative-decoding",
    "New reinforcement learning methods": "new-rl-methods",
    "Computer-use agents": "computer-use-agents",
    "Autonomous research agents": "autonomous-research-agents",
}


def test_shape_and_references():
    domains = [d["id"] for d in taxonomy.domains()]
    assert len(domains) == len(set(domains)) == 14
    slugs = [c["slug"] for c in taxonomy.concepts()]
    assert len(slugs) == len(set(slugs))
    assert 200 <= len(slugs) <= 320
    for concept in CONCEPTS.values():
        assert concept["domain"] in domains, concept["slug"]
        assert concept["importance"] in {"core", "useful", "advanced"}
        assert concept["description"] and concept["description"].endswith(".")
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", concept["slug"])
        for other in concept["prerequisites"]:
            assert other in CONCEPTS, f"{concept['slug']} needs unknown {other}"
        assert concept["parent"] is None or concept["parent"] in CONCEPTS
    assert {c["domain"] for c in CONCEPTS.values()} == set(domains)


def test_prerequisites_are_acyclic():
    done: set[str] = set()

    def visit(slug: str, path: tuple[str, ...]) -> None:
        assert slug not in path, f"cycle: {' -> '.join([*path, slug])}"
        if slug in done:
            return
        for other in CONCEPTS[slug]["prerequisites"]:
            visit(other, (*path, slug))
        done.add(slug)

    for slug in CONCEPTS:
        visit(slug, ())


@pytest.mark.parametrize(("wording", "slug"), list(EMERGING.items()))
def test_every_emerging_technology_is_matched(wording, slug):
    assert slug in taxonomy.match(f"A short note about {wording} this week.")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("We route tokens through a MoE layer.", {"mixture-of-experts", "tokenisation"} - {"tokenisation"}),
        ("Moe said the meeting moved.", set()),
        ("Pay attention to the deadline.", set()),
        ("The attention mechanism scores every token.", {"attention"}),
        ("We enabled paged attention.", {"paged-attention"}),
        ("Speculative-decoding with EAGLE-3 drafts.", {"speculative-decoding", "eagle"}),
        ("A bald eagle flew past.", set()),
        ("The acceptance rate was 62%.", {"speculative-acceptance-algorithm"}),
        ("We added a vector database.", {"vector-databases"}),
        ("Cross-entropy went down.", {"cross-entropy"}),
        ("It costs a fraction of the old price.", set()),
        ("A pure function in Python.", set()),
        ("Fix the regression in the login page.", set()),
        ("Quantised weights and LoRA adapters.", {"quantisation", "lora"}),
        ("We compared matrices and vectors.", {"matrices", "vectors"}),
        ("Check the AWS SSM parameter.", {"cloud-infrastructure"}),
        ("Bayesian inference is different.", {"bayes-theorem"}),
        ("The paragraph mentions ragged edges.", set()),
    ],
)
def test_tricky_matches(text, expected):
    assert set(taxonomy.match(text)) == expected


def test_match_order_repeats_and_barriers():
    assert taxonomy.match("KV cache, then CUDA, then KV cache.") == ["kv-cache", "cuda"]
    assert taxonomy.matcher().find("KV cache and kv cache") == ["kv-cache", "kv-cache"]
    # words either side of a full stop are never joined into one alias
    assert "vector-databases" not in taxonomy.match("Normalise the vector. Database next.")


def test_domain_of():
    assert taxonomy.domain_of("speculative-decoding") == "inference"
    assert taxonomy.domain_of("nope") == ""


def test_match_is_fast_enough_for_ingest():
    text = "We tuned vLLM continuous batching and KV cache on an H100 with speculative decoding. " * 40
    start = time.perf_counter()
    for _ in range(50):
        taxonomy.match(text)
    assert time.perf_counter() - start < 3.0
