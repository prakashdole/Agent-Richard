"""OpenRouter's documented public model catalogue (auth optional). Figures are labelled as
"reported by OpenRouter listing": they describe OpenRouter's offering, not the developer's."""

import re
from datetime import UTC, datetime, timedelta

from server import clock
from server.intel.adapters import Batch, Context, Item, SourceError, require_json
from server.intel.textutil import clean

API = "https://openrouter.ai/api/v1/models"
LISTING = "OpenRouter listing"
PRICE_KEYS = {"prompt": "input", "completion": "output", "input_cache_read": "cached_input"}


def per_million(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number * 1_000_000, 6) if 0 < number < 1 else None


def display_name(row: dict) -> str:
    name = clean(row.get("name"), 200) or row.get("id", "")
    return name.split(": ", 1)[-1]


def parse_models(payload: dict, *, now, new_days: int = 30) -> Batch:
    batch = Batch()
    observed = clock.iso(now)
    for row in payload.get("data") or []:
        model_id = str(row.get("id", ""))
        # ":free" variants and "~" aliases repeat a base entry.
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", model_id):
            continue
        url = f"https://openrouter.ai/{model_id}"
        try:
            created = datetime.fromtimestamp(int(row["created"]), UTC)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            created = None
        architecture = row.get("architecture") or {}
        pricing = row.get("pricing") or {}
        prices = {kind: per_million(pricing.get(key)) for key, kind in PRICE_KEYS.items()}
        name = display_name(row)
        entry = {
            "origin": "openrouter",
            "listing_id": model_id,
            "name": name,
            "org": model_id.split("/", 1)[0],
            "url": url,
            "created_at": clock.iso(created) if created else None,
            "context_length": row.get("context_length")
            if isinstance(row.get("context_length"), int)
            else None,
            "max_output": (row.get("top_provider") or {}).get("max_completion_tokens"),
            "input_modalities": architecture.get("input_modalities") or [],
            "output_modalities": architecture.get("output_modalities") or [],
            "parameters": row.get("supported_parameters") or [],
            "huggingface_id": row.get("hugging_face_id") or None,
            "open_weights": row.get("is_open_weight"),
            "expires_at": row.get("expiration_date"),
            "prices": prices,
        }
        batch.bench_models.append(entry)
        for kind, price in prices.items():
            if price is not None:
                batch.prices.append(
                    {
                        "model_name": name,
                        "listing_id": model_id,
                        "provider": LISTING,
                        "kind": kind,
                        "price": price,
                        "unit": "per_1m_tokens",
                        "gpu": None,
                        "observed_at": observed,
                        "source_url": url,
                        "source_name": LISTING,
                    }
                )
        if created and created >= now - timedelta(days=new_days):
            batch.items.append(
                Item(
                    native_id=model_id,
                    url=url,
                    title=clean(row.get("name"), 200) or model_id,
                    summary=clean(row.get("description"), 600) or None,
                    author=model_id.split("/", 1)[0],
                    published_at=clock.iso(created),
                    platform="openrouter",
                    item_type="model",
                    raw={**entry, "model_id": entry["huggingface_id"], "model_name": name},
                )
            )
    if not batch.bench_models:
        raise SourceError("The model list was empty or changed shape.", "format", retryable=False)
    return batch


def parse_endpoints(payload: dict, *, now) -> list[dict]:
    data = payload.get("data") or {}
    model_id = str(data.get("id", ""))
    name = display_name(data)
    observed = clock.iso(now)
    best: dict[tuple[str, str], dict] = {}
    for endpoint in data.get("endpoints") or []:
        provider = clean(endpoint.get("provider_name"), 80)
        if not provider or endpoint.get("status", 0) not in (0, None):
            continue
        for key, kind in PRICE_KEYS.items():
            price = per_million((endpoint.get("pricing") or {}).get(key))
            if price is None:
                continue
            row = {
                "model_name": name,
                "listing_id": model_id,
                "provider": f"{provider} (via OpenRouter)",
                "kind": kind,
                "price": price,
                "unit": "per_1m_tokens",
                "gpu": None,
                "observed_at": observed,
                "source_url": f"https://openrouter.ai/{model_id}",
                "source_name": LISTING,
            }
            current = best.get((provider, kind))
            if not current or price < current["price"]:
                best[(provider, kind)] = row
    return list(best.values())


def fetch_models(ctx: Context) -> Batch:
    result = ctx.get(API, max_bytes=8_000_000, timeout=30)
    return parse_models(require_json(result), now=ctx.now)


def fetch_endpoints(ctx: Context) -> Batch:
    """Per-provider prices for the models the owner uses or watches (config "models")."""
    batch = Batch()
    for model_id in ctx.config.get("models", [])[:15]:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", model_id):
            continue
        try:
            result = ctx.get(f"{API}/{model_id}/endpoints")
        except SourceError as error:
            if error.code in ("offline", "rate_limited"):
                raise
            continue
        batch.prices += parse_endpoints(require_json(result), now=ctx.now)
    return batch
