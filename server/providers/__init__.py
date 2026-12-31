"""Optional external model calls. Off unless the owner configures and enables them.

complete_json() estimates the maximum cost, reserves it under the monthly cap, calls once,
reconciles, and validates the reply. It never retries after a charge it cannot rule out.
The reservation is committed on `conn` before the request leaves, so it cannot be lost.
"""

import sqlite3
from uuid import uuid4

from server import config, db, settings_store, usage
from server.providers import fireworks


class ProviderUnavailable(Exception):
    pass


class BudgetExceeded(Exception):
    pass


class InvalidOutput(Exception):
    pass


def status(conn: sqlite3.Connection, external_processing: bool, workspace: str) -> dict:
    """Settings.providers.fireworks. No secret values, only whether they are present."""
    cfg = fireworks.setup()
    missing = list(cfg.missing)
    if not external_processing:
        missing.append("external_processing")
    return {
        "configured": cfg.configured,
        "enabled": cfg.configured and external_processing and workspace == "owner",
        "models": cfg.models,
        "rates": {
            "input_per_m": cfg.input_rate,
            "output_per_m": cfg.output_rate,
            "checked_on": cfg.checked_on,
        },
        "monthly_cap_usd": cfg.cap,
        "spent_this_month_usd": usage.spent(conn, provider="fireworks"),
        "unknown_charges": usage.unknown_charges(conn, provider="fireworks"),
        "missing": missing,
    }


def preview(task: str, system: str, user_payload, schema: dict, max_output_tokens: int) -> dict:
    """The exact request body that would be sent and its maximum cost. Sends nothing."""
    cfg = fireworks.setup()
    model = fireworks.model_for(task, cfg)
    body = fireworks.request_body(model or "", task, system, user_payload, schema, max_output_tokens)
    known = cfg.input_rate is not None and cfg.output_rate is not None
    return {
        "request": body,
        "url": fireworks.URL,
        "estimated_max_usd": round(fireworks.maximum_cost(body, cfg), 6) if known else None,
    }


def complete_json(
    conn: sqlite3.Connection,
    *,
    task: str,
    system: str,
    user_payload,
    schema: dict,
    max_output_tokens: int,
    meta: dict | None = None,
) -> dict:
    """Return schema-valid JSON from the configured model.

    Raises ProviderUnavailable, BudgetExceeded or InvalidOutput. When `meta` is a dict it is
    filled with the exact request and its cost.
    """
    meta = {} if meta is None else meta
    cfg = fireworks.setup()
    if db.workspace_name(conn) != "owner":
        raise ProviderUnavailable("The sample workspace never calls external services.")
    if not settings_store.value(conn, "external_processing"):
        raise ProviderUnavailable("External processing is turned off in Settings.")
    model = fireworks.model_for(task, cfg)
    if not cfg.configured or not model:
        missing = ", ".join(m for m in cfg.missing) or "a model id for this task"
        raise ProviderUnavailable(f"Fireworks is not configured. Missing: {missing}.")
    if config.load().offline and fireworks.transport is None:
        raise ProviderUnavailable("Richard is in offline mode.")
    if not isinstance(max_output_tokens, int) or not 1 <= max_output_tokens <= 16000:
        raise ProviderUnavailable("The output limit must be between 1 and 16000 tokens.")
    body = fireworks.request_body(model, task, system, user_payload, schema, max_output_tokens)
    ceiling = fireworks.maximum_cost(body, cfg)
    meta.update(model=model, url=fireworks.URL, request=body, estimated_max_usd=round(ceiling, 8))
    entry = usage.reserve(
        conn,
        provider="fireworks",
        model=model,
        task=task,
        amount=ceiling,
        cap=cfg.cap,
        request_id=uuid4().hex,
    )
    if entry is None:
        raise BudgetExceeded(
            f"This call could cost up to ${ceiling:.4f}, which would pass your ${cfg.cap:g} monthly cap."
        )
    try:
        result = fireworks.call(body)
    except fireworks.Rejected as error:
        usage.settle(conn, entry, actual=0.0)
        meta.update(actual_usd=0.0, unknown_cost=False)
        raise ProviderUnavailable(str(error)) from None
    except fireworks.Ambiguous as error:
        meta.update(actual_usd=None, unknown_cost=True)
        raise ProviderUnavailable(
            f"{error} The charge is unknown, so ${ceiling:.4f} stays reserved. Check Fireworks before retrying."
        ) from None
    actual = fireworks.cost(result["input_tokens"], result["output_tokens"], cfg)
    usage.settle(
        conn,
        entry,
        actual=actual,
        input_tokens=result["input_tokens"],
        output_tokens=result["output_tokens"],
    )
    meta.update(
        actual_usd=round(actual, 8),
        unknown_cost=False,
        input_tokens=result["input_tokens"],
        output_tokens=result["output_tokens"],
    )
    try:
        return fireworks.validated_output(result["payload"], schema)
    except ValueError as error:
        raise InvalidOutput(str(error)) from None
