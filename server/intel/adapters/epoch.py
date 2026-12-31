"""Epoch AI benchmarking data (CC BY 4.0): Epoch's own evaluations and attributed external rows.

Only rows whose reporter is known are imported. Epoch's own runs are independent. External
rows need a per-row source; rows without one (for example HLE and ARC-AGI-2) are skipped.
"""

import csv
import io
import math
import re
import zipfile

from server import clock
from server.intel.adapters import Batch, Context, SourceError

URL = "https://epoch.ai/data/benchmark_data.zip"
HUB = "https://epoch.ai/benchmarks"
NAME = "Epoch AI Benchmarking Hub (CC BY 4.0)"
BEST = "Best score (across scorers)"
EFFORT = re.compile(r"_(minimal|none|low|medium|high|xhigh|max|thinking|unknown|\d+k)$", re.IGNORECASE)
# (file, benchmark id, score column, multiplier, benchmark version, unit, how the reporter is decided)
FILES = [
    ("gpqa_diamond.csv", "gpqa", BEST, 100, "GPQA Diamond", "%", "epoch"),
    ("swe_bench_verified.csv", "swe-bench", BEST, 100, "Verified", "%", "epoch"),
    ("frontiermath_tiers_1_3_v2.csv", "frontiermath", BEST, 100, "Tiers 1-3 v2", "%", "epoch"),
    ("frontiermath_tier_4_v2.csv", "frontiermath-tier-4", BEST, 100, "Tier 4 v2", "%", "epoch"),
    ("otis_mock_aime_2024_2025.csv", "aime", BEST, 100, "OTIS Mock AIME 2024-2025", "%", "epoch"),
    ("simpleqa_verified.csv", "simpleqa", BEST, 100, "Verified", "%", "epoch"),
    ("arc_agi_external.csv", "arc-agi", "Score", 100, "ARC-AGI-1", "%", "row"),
    ("terminalbench_external.csv", "terminal-bench", "Accuracy mean", 100, "2.0", "%", "row"),
    ("mmlu_external.csv", "mmlu", "EM", 100, "MMLU", "%", "crfm"),
    ("aider_polyglot_external.csv", "aider-polyglot", "Percent correct", 1, "polyglot", "%", "row"),
    ("webdev_arena_external.csv", "arena", "Arena Score", 1, "WebDev Arena", "Elo", "row"),
]
SINCE = "2025-01-01"


def split_version(model_version: str) -> tuple[str, str | None]:
    """'gpt-5.5_xhigh' -> ('gpt-5.5', 'xhigh'). '_unknown' means the effort was not recorded."""
    match = EFFORT.search(model_version)
    if not match:
        return model_version, None
    effort = match[1].lower()
    return model_version[: match.start()], None if effort == "unknown" else effort


def _link(row: dict) -> str | None:
    for key in ("Source link", "Source Link", "Source link (site from table)", "Source", "Log viewer"):
        value = (row.get(key) or "").strip()
        if value.startswith("https://"):
            return value
    return None


def _read(archive: zipfile.ZipFile, name: str) -> list[dict]:
    try:
        info = archive.getinfo(name)
    except KeyError:
        return []
    if info.file_size > 8_000_000:
        return []
    return list(csv.DictReader(io.StringIO(archive.read(name).decode("utf-8", errors="replace"))))


def _attribute(row: dict, reporter: str, config: dict) -> tuple[str, str, str] | None:
    """(reported_by, source_url, source_name), or None when the reporter cannot be known."""
    link = _link(row)
    if reporter == "epoch":
        return "independent", link or HUB, NAME
    if not link:
        return None
    if reporter == "crfm":
        if "CRFM" not in (row.get("Source") or ""):
            return None
        config["prompt_strategy"] = f"{row['Shots']}-shot" if row.get("Shots") else None
        return "independent", link, f"Stanford CRFM Leaderboard, via {NAME}"
    agent_org = (row.get("Agent Org") or "").strip().lower()
    model_org = (row.get("Model Org") or row.get("Organization") or "").strip().lower()
    reported_by = "company" if agent_org and agent_org == model_org else "independent"
    label = (row.get("Source") or "").strip()
    if not label or label.startswith("https://"):
        label = f"{link.split('/')[2]} leaderboard"
    if row.get("Agent"):
        config["tools"] = f"agent: {row['Agent'][:80]}"
    if row.get("Cost per task"):
        config["cost_basis"] = f"{row['Cost per task']} USD per task"
    elif row.get("Cost"):
        config["cost_basis"] = f"{row['Cost']} USD per run"
    return reported_by, link, f"{label}, via {NAME}"


def parse_zip(content: bytes, *, now) -> Batch:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        raise SourceError("The benchmark archive could not be opened.", "format", retryable=False) from None
    batch = Batch()
    retrieved = clock.iso(now)
    metadata = {
        row["model_version"]: row for row in _read(archive, "model_metadata.csv") if row.get("model_version")
    }
    seen_models: set[str] = set()
    for file, benchmark, column, scale, version, unit, reporter in FILES:
        for row in _read(archive, file):
            model_version = (row.get("Model version") or "").strip()
            released = (row.get("Release date") or "").strip()
            try:
                score = float(row.get(column) or "") * scale
            except ValueError:
                continue
            if not model_version or released < SINCE or math.isnan(score):
                continue
            base, effort = split_version(model_version)
            config = {"benchmark_version": version, "reasoning_budget": effort}
            attribution = _attribute(row, reporter, config)
            if not attribution:
                continue
            facts = metadata.get(model_version, {})
            name = (facts.get("display_name") or row.get("Name") or base).strip()
            name = re.sub(
                r"\s*\((minimal|none|low|medium|high|xhigh|max|thinking)[^)]*\)\s*$",
                "",
                name,
                flags=re.IGNORECASE,
            )
            organisation = (facts.get("organization") or row.get("Organization") or "").strip() or None
            if base.lower() not in seen_models:
                seen_models.add(base.lower())
                access = facts.get("accessibility") or ""
                batch.bench_models.append(
                    {
                        "origin": "epoch",
                        "listing_id": base,
                        "name": name,
                        "org": organisation,
                        "url": HUB,
                        "release_date": (facts.get("date") or released)[:10] or None,
                        "open_weights": access.startswith("Open weights") if access else None,
                    }
                )
            batch.results.append(
                {
                    "benchmark_id": benchmark,
                    "listing_id": base,
                    "model_name": name,
                    "org": organisation,
                    "score": round(score, 4),
                    "unit": unit,
                    "reported_by": attribution[0],
                    "source_url": attribution[1],
                    "source_name": attribution[2],
                    "retrieved_at": retrieved,
                    "evaluated_at": (row.get("Started at") or row.get("Run date") or "")[:10] or None,
                    "config": config,
                    "dedupe_key": f"epoch:{file}:{row.get('id') or model_version + str(row.get('Agent'))}",
                }
            )
    if not batch.results:
        raise SourceError("No benchmark rows matched the expected columns.", "format", retryable=False)
    return batch


def fetch(ctx: Context) -> Batch:
    result = ctx.get(URL, max_bytes=20_000_000, timeout=60)
    return parse_zip(result.content, now=ctx.now)
