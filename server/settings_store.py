"""Owner settings: defaults, validation and the derived provider and social status."""

import json
import sqlite3
from collections.abc import Callable
from copy import deepcopy
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from server import clock, db
from server.errors import ApiError
from server.intel import x_accounts

FACTORS = (
    "global_importance",
    "personal_relevance",
    "novelty",
    "credibility",
    "practical_usefulness",
    "technical_significance",
    "business_relevance",
    "urgency",
)

DEFAULT_WEIGHTS = {
    "global_importance": 0.80,
    "personal_relevance": 1.00,
    "novelty": 0.10,
    "credibility": 0.20,
    "practical_usefulness": 0.15,
    "technical_significance": 0.15,
    "business_relevance": 0.05,
    "urgency": 0.05,
}

DEFAULTS: dict[str, Any] = {
    "timezone": clock.DEFAULT_TZ,
    "display_name": "Prakash",
    "interests": ["GPU inference", "LLM serving", "transformers", "maths"],
    "followed_topics": [
        "speculative-decoding",
        "quantisation",
        "kv-cache",
        "continuous-batching",
        "attention",
        "transformers",
        "cuda",
        "gpu-architecture",
        "linear-algebra",
        "probability",
    ],
    "muted_sources": [],
    "ranking_weights": DEFAULT_WEIGHTS,
    "briefing_weights": {"global": 0.5, "personal": 0.5},
    "refresh_interval_minutes": 180,
    "background_updates": True,
    "curriculum": [],
    "startup": {"name": "", "focus": []},
    "used_models": [],
    "used_providers": [],
    "external_processing": False,
    "openreview_venue": "ICLR.cc/2026/Conference",
    # The topic search and the owner's watch list. Nothing is sent until X is configured with a cap.
    "x_queries": x_accounts.default_queries(),
}


def _strings(limit: int, length: int = 120) -> Callable[[Any], list[str]]:
    def check(value: Any) -> list[str]:
        if not isinstance(value, list) or len(value) > limit:
            raise ValueError(f"Use a list of at most {limit} short values.")
        out: list[str] = []
        for entry in value:
            if not isinstance(entry, str) or not entry.strip() or len(entry) > length:
                raise ValueError(f"Each value must be 1 to {length} characters of text.")
            if entry.strip() not in out:
                out.append(entry.strip())
        return out

    return check


def _text(minimum: int, length: int) -> Callable[[Any], str]:
    def check(value: Any) -> str:
        if not isinstance(value, str) or not minimum <= len(value.strip()) <= length:
            raise ValueError(f"Use {minimum} to {length} characters of text.")
        return value.strip()

    return check


def _timezone(value: Any) -> str:
    try:
        if not isinstance(value, str) or not value:
            raise ValueError
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Choose an IANA timezone such as Asia/Kolkata.") from None
    return value


def _bool(value: Any) -> bool:
    if type(value) is not bool:
        raise ValueError("Use true or false.")
    return value


def _weights(keys: tuple[str, ...]) -> Callable[[Any], dict[str, float]]:
    def check(value: Any) -> dict[str, float]:
        if not isinstance(value, dict) or not value or set(value) - set(keys):
            raise ValueError("Use weights for: " + ", ".join(keys) + ".")
        out = {}
        for name, weight in value.items():
            if isinstance(weight, bool) or not isinstance(weight, int | float) or not 0 <= weight <= 1:
                raise ValueError("Each weight must be a number from 0 to 1.")
            out[name] = float(weight)
        return out

    return check


def _interval(value: Any) -> int:
    if type(value) is not int or not 15 <= value <= 10080:
        raise ValueError("Choose 15 to 10080 minutes.")
    return value


def _startup(value: Any) -> dict:
    if not isinstance(value, dict) or set(value) - {"name", "focus"}:
        raise ValueError("Use a name and a list of focus areas.")
    return {
        "name": _text(0, 120)(value.get("name", "")),
        "focus": _strings(30)(value.get("focus", [])),
    }


def _venue(value: Any) -> str | None:
    if value is None or value == "":
        return None
    return _text(3, 120)(value)


VALIDATORS: dict[str, Callable[[Any], Any]] = {
    "timezone": _timezone,
    "display_name": _text(1, 80),
    "interests": _strings(50),
    "followed_topics": _strings(200),
    "muted_sources": _strings(200),
    "ranking_weights": _weights(FACTORS),
    "briefing_weights": _weights(("global", "personal")),
    "refresh_interval_minutes": _interval,
    "background_updates": _bool,
    "curriculum": _strings(600),
    "startup": _startup,
    "used_models": _strings(50),
    "used_providers": _strings(50),
    "external_processing": _bool,
    "openreview_venue": _venue,
    "x_queries": _strings(5, 480),
}


def value(conn: sqlite3.Connection, key: str) -> Any:
    row = conn.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else deepcopy(DEFAULTS[key])


def stored(conn: sqlite3.Connection) -> dict:
    """Owner-editable settings only (no derived status). Used by export and ranking."""
    out = deepcopy(DEFAULTS)
    for key, raw in conn.execute("SELECT key, value_json FROM settings"):
        if key in out:
            out[key] = json.loads(raw)
    # The sample workspace never calls X, so it carries no accounts.
    if db.workspace_name(conn) == "sample":
        out["x_queries"] = []
    out["ranking_weights"] = {**DEFAULT_WEIGHTS, **out["ranking_weights"]}
    out["briefing_weights"] = {**DEFAULTS["briefing_weights"], **out["briefing_weights"]}
    return out


def get(conn: sqlite3.Connection) -> dict:
    """The full `Settings` shape of CONTRACT §8."""
    from server import providers
    from server.intel import registry
    from server.providers import x_billing

    data = stored(conn)
    workspace = db.workspace_name(conn)
    data["workspace"] = workspace
    data["providers"] = {
        "fireworks": providers.status(conn, data["external_processing"], workspace),
        "x": x_billing.status(conn),
    }
    data["social"] = registry.social_status(conn)
    return data


def update(conn: sqlite3.Connection, patch: dict) -> dict:
    if not isinstance(patch, dict):
        raise ApiError(422, "invalid", "Send a JSON object of settings.")
    fields: dict[str, str] = {}
    changes: dict[str, Any] = {}
    for key, raw in patch.items():
        if key not in VALIDATORS:
            fields[key] = "This setting is read-only or unknown."
            continue
        try:
            changes[key] = VALIDATORS[key](raw)
        except ValueError as error:
            fields[key] = str(error)
    if not fields:
        current = stored(conn)
        for key in ("ranking_weights", "briefing_weights"):
            if key in changes:
                changes[key] = {**current[key], **changes[key]}
                if not any(changes[key].values()):
                    fields[key] = "At least one weight must be above 0."
    if fields:
        raise ApiError(422, "invalid", "Check the highlighted settings.", fields=fields)
    for key, new in changes.items():
        conn.execute(
            "INSERT INTO settings(key, value_json) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
            (key, json.dumps(new, ensure_ascii=False)),
        )
    return get(conn)
