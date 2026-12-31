"""Hugging Face Hub public API: daily papers, trending models, newest models of watched orgs."""

import re
from datetime import timedelta
from urllib.parse import urlencode

from server import clock
from server.intel.adapters import Batch, Context, Item, SourceError, require_json
from server.intel.textutil import clean

API = "https://huggingface.co/api"
EXPAND = [
    "createdAt",
    "lastModified",
    "safetensors",
    "config",
    "cardData",
    "tags",
    "pipeline_tag",
    "likes",
    "downloads",
    "gated",
    "author",
    "baseModels",
]
# Re-uploads of the same weights in another format are not new models.
QUANT_NAME = re.compile(
    r"[-_.](gguf|awq|gptq|fp8|nvfp4|onnx|mlx|int4|int8|bnb|4bit|8bit|qat|exl2|openvino|comfyui|lora|loras)([-_.]|$)",
    re.IGNORECASE,
)
DERIVED = {"quantized", "adapter", "merge"}


def parse_daily_papers(payload: list) -> list[Item]:
    items = []
    for row in payload:
        paper = row.get("paper") or {}
        identifier = str(paper.get("id", ""))
        title = clean(paper.get("title") or row.get("title"), 300)
        if not re.fullmatch(r"\d{4}\.\d{4,5}", identifier) or not title:
            continue
        published = clock.parse(paper.get("publishedAt") or row.get("publishedAt"))
        organisation = (paper.get("organization") or row.get("organization") or {}).get("fullname")
        authors = [clean(a.get("name"), 80) for a in paper.get("authors") or [] if not a.get("hidden")]
        items.append(
            Item(
                native_id=identifier,
                url=f"https://arxiv.org/abs/{identifier}",
                title=title,
                summary=clean(paper.get("summary") or row.get("summary"), 2400) or None,
                author=", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "") or None,
                published_at=clock.iso(published) if published else None,
                platform="huggingface",
                item_type="paper",
                engagement={
                    "hf_upvotes": paper.get("upvotes"),
                    "comments": row.get("numComments"),
                },
                raw={
                    "authors": [a for a in authors if a][:40],
                    "code_url": paper.get("githubRepo"),
                    "org": clean(organisation, 120) or None,
                    "discussion_url": f"https://huggingface.co/papers/{identifier}",
                },
            )
        )
    return items


def parse_models(payload: list, *, now, max_age_days: int = 30, trending: bool = False) -> list[Item]:
    items = []
    oldest = now - timedelta(days=max_age_days)
    for row in payload:
        model_id = row.get("id") or row.get("modelId") or ""
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", model_id) or row.get("private"):
            continue
        base = row.get("baseModels") or {}
        if base.get("relation") in DERIVED or QUANT_NAME.search(model_id.split("/", 1)[1]):
            continue
        created = clock.parse(row.get("createdAt"))
        if not created or created < oldest:
            continue
        card = row.get("cardData") or {}
        config = row.get("config") or {}
        tags = [t for t in row.get("tags") or [] if isinstance(t, str)]
        license_name = card.get("license") or next((t[8:] for t in tags if t.startswith("license:")), None)
        items.append(
            Item(
                native_id=model_id,
                url=f"https://huggingface.co/{model_id}",
                title=model_id,
                summary=None,
                author=row.get("author") or model_id.split("/", 1)[0],
                published_at=clock.iso(created),
                platform="huggingface",
                item_type="model",
                engagement={"hf_likes": row.get("likes"), "hf_downloads": row.get("downloads")},
                raw={
                    "model_id": model_id,
                    "pipeline_tag": row.get("pipeline_tag"),
                    "model_type": config.get("model_type"),
                    "architectures": config.get("architectures"),
                    "params_total": (row.get("safetensors") or {}).get("total"),
                    "license": license_name if isinstance(license_name, str) else None,
                    "base_model": [m.get("id") for m in base.get("models") or []][:3],
                    "base_relation": base.get("relation"),
                    "gated": bool(row.get("gated")),
                    "tags": tags[:40],
                    "trending": trending,
                },
            )
        )
    return items


def _query(**params) -> str:
    pairs = list(params.items()) + [("expand[]", field) for field in EXPAND]
    return f"{API}/models?{urlencode(pairs)}"


def fetch_daily_papers(ctx: Context) -> Batch:
    result = ctx.get(f"{API}/daily_papers?limit=50")
    return Batch(items=parse_daily_papers(require_json(result, list)))


def fetch_trending(ctx: Context) -> Batch:
    result = ctx.get(_query(sort="trendingScore", limit=60), max_bytes=8_000_000, timeout=20)
    return Batch(items=parse_models(require_json(result, list), now=ctx.now, trending=True))


def fetch_orgs(ctx: Context) -> Batch:
    """Newest models of each watched organisation. One failing org does not stop the others."""
    items, errors, orgs = [], [], ctx.config.get("orgs", [])
    for org in orgs:
        try:
            result = ctx.get(
                _query(author=org, sort="createdAt", direction=-1, limit=15), max_bytes=4_000_000
            )
            items += parse_models(require_json(result, list), now=ctx.now)
        except SourceError as error:
            if error.code in ("offline", "rate_limited"):
                raise
            errors.append(error)
    if errors and len(errors) == len(orgs):
        raise errors[0]
    return Batch(items=items)
