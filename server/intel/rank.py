"""Importance ranking (SPEC §3.4). Pure functions: the same inputs give the same result.

Eight factors, each 0..1 with plain reasons that name their inputs. Rules and default
weights are documented in docs/ranking.md. Popularity can raise global importance; it
never touches credibility.
"""

from datetime import datetime

from server import clock
from server.settings_store import DEFAULT_WEIGHTS, FACTORS

KIND_BASE = {
    "model_release": 0.45, "capability": 0.40, "industry": 0.35, "hardware": 0.35, "pricing": 0.30,
    "inference": 0.30, "product": 0.25, "benchmark": 0.25, "technology": 0.20, "paper": 0.15,
    "repo": 0.15, "social": 0.15, "other": 0.10,
}  # fmt: skip
MAJOR = {
    "openai": "OpenAI", "anthropic": "Anthropic", "google-deepmind": "Google DeepMind", "meta": "Meta",
    "nvidia": "NVIDIA", "deepseek": "DeepSeek", "mistral": "Mistral", "qwen": "Qwen",
}  # fmt: skip
EVIDENCE_VALUE = {
    "independent_test": 0.90, "author_report": 0.70, "demo_only": 0.35,
    "unverified": 0.35, "disputed": 0.20, "rumour": 0.10,
}  # fmt: skip
EVIDENCE_REASON = {
    "independent_test": "Independently tested by a separate party",
    "author_report": "Reported by its author or developer",
    "demo_only": "Only a demonstration, no method",
    "unverified": "No author source or independent test",
    "disputed": "Disputed or not reproduced",
    "rumour": "Rumour or leak",
}
WATCH_BELOW = 0.5
HIGH, MEDIUM = 65, 40
BREAKING_SCORE, BREAKING_HOURS = 70, 36


def _factor(value: float, reasons: list[str]) -> dict:
    return {"value": max(0.0, min(1.0, value)), "reasons": reasons}


def _age_days(dev: dict, now: datetime) -> float:
    moment = clock.parse(dev.get("published_at")) or clock.parse(dev.get("first_seen_at")) or now
    return max(0.0, (now - moment).total_seconds() / 86400)


def _names(values) -> list[tuple[str, str | None]]:
    """Profile lists may hold strings or {name|technology|value, project|title} records."""
    out = []
    for value in values or []:
        if isinstance(value, str) and value.strip():
            out.append((value.strip(), None))
        elif isinstance(value, dict):
            name = value.get("name") or value.get("technology") or value.get("value") or value.get("model")
            if name:
                out.append((str(name), value.get("project") or value.get("title")))
    return out


def _squash(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _label(slug: str) -> str:
    return slug.replace("-", " ")


class Haystack:
    """What a development mentions, prepared once for whole-name matching."""

    def __init__(self, dev: dict):
        words = f"{dev.get('title', '')} {dev.get('summary') or ''}".lower()
        self.text = " " + "".join(c if c.isalnum() or c in ".+" else " " for c in words) + " "
        self.exact = {
            _squash(v) for key in ("engines", "gpus", "model_names", "concepts") for v in dev.get(key) or []
        }

    def has(self, name: str) -> bool:
        squashed = _squash(name)
        if len(squashed) < 2:
            return False
        if squashed in self.exact:
            return True
        phrase = " " + "".join(c if c.isalnum() or c in ".+" else " " for c in name.lower()).strip() + " "
        return len(phrase) > 3 and phrase in self.text


def personal_relevance(dev: dict, profile: dict) -> dict:
    """Connection to the owner's recorded interests and work."""
    hay = Haystack(dev)
    concepts = dev.get("concepts") or []
    parts: list[tuple[float, str]] = []

    weights = profile.get("concept_weights") or {}
    weighted = sorted(((weights.get(c, 0), c) for c in concepts if weights.get(c, 0) > 0), reverse=True)
    if weighted:
        value = 0.45 * weighted[0][0] + 0.05 * min(3, len(weighted) - 1)
        parts.append((value, "You have been working on " + _label(weighted[0][1])))

    def match(key: str, value: float, sentence: str) -> None:
        for name, context in _names(profile.get(key)):
            if hay.has(name):
                parts.append((value, sentence.format(name=_label(name), context=context or name)))
                return

    match("used_models", 0.55, "Mentions a model you use ({name})")
    match("project_technologies", 0.45, "Matches your project '{context}' ({name})")
    match("experiment_engines", 0.35, "Uses an engine from your experiments ({name})")
    match("experiment_gpus", 0.30, "Concerns a GPU from your experiments ({name})")
    match("experiment_models", 0.35, "Concerns a model from your experiments ({name})")
    match("used_providers", 0.30, "Concerns a provider you use ({name})")
    match("interests", 0.20, "Matches your interest in {name}")
    for key, value, sentence in (
        ("followed_topics", 0.30, "You follow {name}"),
        ("open_question_concepts", 0.30, "Relates to an open question of yours ({name})"),
        ("problem_concepts", 0.30, "Relates to a problem you recorded ({name})"),
    ):
        wanted = {n for n, _ in _names(profile.get(key))}
        hit = next((c for c in concepts if c in wanted), None)
        if hit is None and key == "followed_topics":
            hit = next((n for n in wanted if hay.has(n)), None)
        if hit:
            parts.append((value, sentence.format(name=_label(hit))))
    watched = {n for n, _ in _names(profile.get("watched_companies"))}
    company = next((c for c in dev.get("companies") or [] if c in watched), None)
    if company:
        parts.append((0.10, f"From a company you watch ({company.replace('-', ' ')})"))

    parts.sort(key=lambda p: p[0], reverse=True)
    if not parts:
        return _factor(0.0, ["No link to your recorded interests or work"])
    # The strongest link counts fully, further links add half their value.
    value = parts[0][0] + 0.5 * sum(v for v, _ in parts[1:])
    return _factor(value, [reason for _, reason in parts[:3]])


def global_importance(dev: dict) -> dict:
    kind = dev.get("kind", "other")
    value = KIND_BASE.get(kind, 0.1)
    reasons = []
    sources = int(dev.get("independent_count") or 0)
    if sources:
        value += min(0.3, 0.1 * sources)
        reasons.append(f"Covered by {sources + 1} independent sources")
    popularity = dev.get("popularity") or {}
    boost, why = 0.0, None
    for key, high, medium, label in (
        ("hn_points", 300, 100, "{} points on Hacker News"),
        ("hf_upvotes", 50, 10, "{} upvotes on Hugging Face"),
        ("stars", 2000, 500, "{} GitHub stars"),
        ("hf_likes", 500, 100, "{} likes on Hugging Face"),
    ):
        number = popularity.get(key) or 0
        amount = 0.25 if number >= high else 0.12 if number >= medium else 0.0
        if amount > boost:
            boost, why = amount, label.format(number)
    if why:
        value += boost
        reasons.append(why)
    major = next((c for c in dev.get("companies") or [] if c in MAJOR), None)
    if major and dev.get("official"):
        value += 0.25 if kind in ("model_release", "product", "hardware", "pricing") else 0.1
        reasons.append(f"Announced by {MAJOR[major]}")
    if not reasons:
        reasons.append(f"A single source reports this {_label(kind).replace('_', ' ')}")
    return _factor(value, reasons)


def novelty(dev: dict, now: datetime) -> dict:
    age = _age_days(dev, now)
    kind = dev.get("kind")
    subkinds = set(dev.get("subkinds") or [])
    value = 0.8 if age <= 3 else 0.55 if age <= 14 else 0.25
    reasons = [
        f"{'New' if age <= 3 else 'Published'} {int(age)} day(s) ago" if age >= 1 else "Published today"
    ]
    if subkinds & {"release", "engine_update"} or kind == "social":
        value *= 0.6
        reasons.append("An update or discussion of something that exists")
    if subkinds & {
        "new_capability",
        "math_solution",
        "algorithm_discovery",
        "new_architecture",
        "new_repository",
    }:
        value += 0.2
        reasons.append("Described as a first or a new method")
    return _factor(value, reasons)


def credibility(dev: dict) -> dict:
    evidence = dev.get("evidence", "unverified")
    value = EVIDENCE_VALUE.get(evidence, 0.35)
    reasons = [EVIDENCE_REASON.get(evidence, "Unverified")]
    replications = int(dev.get("replication_count") or 0)
    if replications and evidence == "independent_test":
        value += min(0.1, 0.05 * (replications - 1))
        reasons.append(f"{replications} reproduction(s) linked")
    return _factor(value, reasons)


def practical_usefulness(dev: dict) -> dict:
    kind, subkinds = dev.get("kind"), set(dev.get("subkinds") or [])
    if "rumour" in subkinds or dev.get("evidence") == "rumour":
        return _factor(0.05, ["Not released, so nothing to use yet"])
    if "open_weight" in subkinds or "weights_available" in subkinds:
        return _factor(0.75, ["Weights can be downloaded"])
    if "code_released" in subkinds:
        return _factor(0.70, ["Code is released"])
    if "engine_update" in subkinds or "release" in subkinds:
        return _factor(0.80, ["A software release you can install"])
    base = {
        "repo": (0.65, "Source code you can try"),
        "product": (0.60, "A product you can try"),
        "pricing": (0.60, "Changes what a service costs"),
        "model_release": (0.55, "A model you can call or evaluate"),
        "inference": (0.55, "Applies to model serving"),
        "hardware": (0.30, "Hardware you could rent or buy later"),
        "paper": (0.30, "Research without released code"),
        "capability": (0.35, "Shows what models can do"),
        "social": (0.30, "A discussion"),
        "industry": (0.15, "Industry news"),
    }.get(kind, (0.2, "No direct use stated"))
    return _factor(base[0], [base[1]])


def technical_significance(dev: dict) -> dict:
    kind, subkinds = dev.get("kind"), set(dev.get("subkinds") or [])
    value = {
        "capability": 0.65, "model_release": 0.55, "hardware": 0.55, "paper": 0.45, "inference": 0.45,
        "benchmark": 0.40, "technology": 0.40, "repo": 0.25, "product": 0.20, "social": 0.20,
        "pricing": 0.10, "industry": 0.10,
    }.get(kind, 0.15)  # fmt: skip
    deep = subkinds & {
        "kernel", "kv_cache", "speculative_decoding", "quantisation", "distributed_inference",
        "new_architecture", "math_discovery", "math_solution", "algorithm_discovery",
        "inference_optimisation", "flash_attention",
    }  # fmt: skip
    if deep:
        value += min(0.3, 0.15 * len(deep))
        return _factor(value, ["Touches " + ", ".join(sorted(_label(d).replace("_", " ") for d in deep)[:3])])
    return _factor(value, [f"Typical depth for a {str(kind).replace('_', ' ')} item"])


def business_relevance(dev: dict, profile: dict) -> dict:
    kind = dev.get("kind")
    value = {"industry": 0.65, "pricing": 0.65, "product": 0.40, "model_release": 0.40, "hardware": 0.30}.get(
        kind, 0.10
    )
    reasons = [f"{str(kind).replace('_', ' ').capitalize()} items affect costs or competition" if value > 0.2
               else "Little direct business effect"]  # fmt: skip
    hay = Haystack(dev)
    for name, _ in _names(profile.get("startup_focus")):
        if hay.has(name):
            value += 0.35
            reasons.insert(0, f"Matches your startup focus '{name}'")
            break
    return _factor(value, reasons)


def urgency(dev: dict, profile: dict, now: datetime) -> dict:
    subkinds = set(dev.get("subkinds") or [])
    if "rumour" in subkinds or dev.get("evidence") == "rumour":
        return _factor(0.10, ["A rumour needs no action"])
    age = _age_days(dev, now)
    value = 0.5 if age <= 1 else 0.3 if age <= 3 else 0.1
    reasons = ["Less than a day old" if age <= 1 else f"{int(age)} days old"]
    if subkinds & {"deprecation", "shutdown", "licensing"}:
        value += 0.4
        reasons.insert(0, "Something is being removed or restricted")
    hay = Haystack(dev)
    used = _names(profile.get("used_models")) + _names(profile.get("used_providers"))
    hit = next((name for name, _ in used if hay.has(name)), None)
    if hit:
        value += 0.3
        reasons.insert(0, f"Concerns something you use ({hit})")
    return _factor(value, reasons)


def factors(dev: dict, profile: dict, now: datetime) -> dict[str, dict]:
    return {
        "global_importance": global_importance(dev),
        "personal_relevance": personal_relevance(dev, profile),
        "novelty": novelty(dev, now),
        "credibility": credibility(dev),
        "practical_usefulness": practical_usefulness(dev),
        "technical_significance": technical_significance(dev),
        "business_relevance": business_relevance(dev, profile),
        "urgency": urgency(dev, profile, now),
    }


def _weighted(values: dict[str, dict], weights: dict, skip: str) -> int:
    used = {name: weights.get(name, DEFAULT_WEIGHTS[name]) for name in FACTORS if name != skip}
    total = sum(used.values())
    if not total:
        return 0
    return round(100 * sum(values[n]["value"] * w for n, w in used.items()) / total)


def scores(values: dict[str, dict], weights: dict) -> tuple[int, int]:
    """(global, personal). Global ignores personal relevance; personal ignores global importance."""
    return _weighted(values, weights, "personal_relevance"), _weighted(values, weights, "global_importance")


def level(score: int) -> str:
    return "high" if score >= HIGH else "medium" if score >= MEDIUM else "low"


def watch_only(values: dict[str, dict]) -> bool:
    return values["credibility"]["value"] < WATCH_BELOW


def is_breaking(global_score: int, values: dict, dev: dict, now: datetime) -> bool:
    return (
        global_score >= BREAKING_SCORE
        and not watch_only(values)
        and _age_days(dev, now) * 24 <= BREAKING_HOURS
    )


def top_reasons(values: dict[str, dict]) -> list[str]:
    """At most two: the strongest personal link, then the strongest global one."""
    out = []
    if values["personal_relevance"]["value"] > 0:
        out.append(values["personal_relevance"]["reasons"][0])
    if values["global_importance"]["reasons"]:
        out.append(values["global_importance"]["reasons"][0])
    if len(out) < 2:
        out.append(values["credibility"]["reasons"][0])
    return out[:2]


def as_list(values: dict[str, dict]) -> list[dict]:
    return [
        {"name": name, "value": round(values[name]["value"], 2), "reasons": values[name]["reasons"]}
        for name in FACTORS
    ]
