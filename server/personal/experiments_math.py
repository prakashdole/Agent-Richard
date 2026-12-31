"""Experiment arithmetic and the explicit rules linking a run to concepts (pure)."""

from __future__ import annotations

from server import taxonomy

COST_FORMULA = "hourly cost ÷ (aggregate tokens per second × 3,600) × 1,000,000"


def cost_per_million(hourly_cost_usd: float | None, aggregate_tps: float | None) -> float | None:
    """USD per million tokens. Unknown unless both inputs exist."""
    if hourly_cost_usd is None or not aggregate_tps or aggregate_tps <= 0:
        return None
    return round(hourly_cost_usd / (aggregate_tps * 3600) * 1_000_000, 4)


def cost_formula(hourly_cost_usd: float | None, aggregate_tps: float | None) -> dict | None:
    cost = cost_per_million(hourly_cost_usd, aggregate_tps)
    if cost is None:
        return None
    return {
        "formula": COST_FORMULA,
        "steps": [
            {"label": "Hourly cost", "value": hourly_cost_usd, "unit": "USD per hour"},
            {"label": "Tokens per hour", "value": round(aggregate_tps * 3600, 2), "unit": "tokens"},
            {"label": "Cost per million tokens", "value": cost, "unit": "USD"},
        ],
    }


def concepts_of(run: dict) -> list[str]:
    """Concepts a recorded run shows in practice. Only fields the owner filled in count."""
    slugs: list[str] = []
    if run.get("engine"):
        slugs += ["inference", *taxonomy.match(run["engine"])]
    precision = (run.get("quantisation") or "").strip().lower()
    if precision and precision not in ("none", "fp16", "bf16", "fp32", "no"):
        slugs += ["quantisation", *taxonomy.match(precision)]
    spec = run.get("spec_decoding") or {}
    if (spec.get("method") or "").strip().lower() not in ("", "none", "off"):
        slugs += ["speculative-decoding", *taxonomy.match(spec["method"])]
        if spec.get("draft_model"):
            slugs.append("draft-models")
        if spec.get("acceptance_rate") is not None:
            slugs.append("speculative-acceptance-algorithm")
    if run.get("gpu"):
        slugs.append("gpu-architecture")
    if run.get("memory_used_gb") is not None:
        slugs.append("gpu-memory")
    for field, slug in (
        ("prefill_tps", "prefill"),
        ("decode_tps", "decode-phase"),
        ("ttft_ms", "ttft"),
        ("aggregate_tps", "throughput-latency"),
    ):
        if run.get(field) is not None:
            slugs.append(slug)
    if (run.get("concurrency") or 0) > 1:
        slugs.append("batching")
    if cost_per_million(run.get("hourly_cost_usd"), run.get("aggregate_tps")) is not None:
        slugs.append("ai-economics")
    return list(dict.fromkeys(slugs))
