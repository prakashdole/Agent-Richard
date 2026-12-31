"""Fireworks cost maths, the cap, ambiguous charges and schema checks, with a fake transport."""

import json

import httpx
import pytest

from server import db, providers, settings_store, usage
from server.providers import fireworks

SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "string"}},
    "required": ["label"],
    "additionalProperties": False,
}
MODEL = "accounts/fireworks/models/test-model"


@pytest.fixture
def ready(conn, monkeypatch):
    for name, value in {
        "FIREWORKS_API_KEY": "test-key-not-real",
        "RICHARD_FIREWORKS_MODEL_CONVERSATION": MODEL,
        "RICHARD_FIREWORKS_INPUT_USD_PER_M": "1.0",
        "RICHARD_FIREWORKS_OUTPUT_USD_PER_M": "2.0",
        "RICHARD_FIREWORKS_RATES_CHECKED_ON": "2026-12-31",
        "RICHARD_MONTHLY_CAP_USD": "1",
    }.items():
        monkeypatch.setenv(name, value)
    settings_store.update(conn, {"external_processing": True})
    conn.commit()
    return monkeypatch


def transport(monkeypatch, handler):
    calls = []

    def record(request):
        calls.append(request)
        return handler(request)

    monkeypatch.setattr(fireworks, "transport", httpx.MockTransport(record))
    return calls


def reply(content, prompt=100, completion=50):
    body = {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion},
    }
    return lambda request: httpx.Response(200, json=body)


def call(conn, meta=None, max_tokens=1000):
    return providers.complete_json(
        conn, task="conversation", system="Label it.", user_payload={"text": "hello"}, schema=SCHEMA,
        max_output_tokens=max_tokens, meta=meta,
    )  # fmt: skip


def test_reserves_the_maximum_then_records_the_actual_cost(conn, ready):
    calls = transport(ready, reply('{"label": "greeting"}', 1000, 500))
    meta = {}
    assert call(conn, meta) == {"label": "greeting"}
    sent = json.loads(calls[0].content)
    assert sent == meta["request"] and sent["model"] == MODEL and sent["max_tokens"] == 1000
    assert sent["response_format"]["json_schema"]["schema"] == SCHEMA
    bound = fireworks.input_token_bound(sent)
    assert meta["estimated_max_usd"] == pytest.approx((bound * 1.0 + 1000 * 2.0) / 1e6)
    assert meta["actual_usd"] == pytest.approx((1000 * 1.0 + 500 * 2.0) / 1e6)
    assert meta["actual_usd"] < meta["estimated_max_usd"]
    assert (
        usage.spent(conn, provider="fireworks") == pytest.approx(0.002)
        and usage.unknown_charges(conn, provider="fireworks") == 0
    )
    assert "test-key-not-real" not in json.dumps(meta)


def test_fenced_json_is_accepted_and_bad_output_is_refused_but_charged(conn, ready):
    transport(ready, reply('```json\n{"label": "ok"}\n```'))
    assert call(conn) == {"label": "ok"}
    for content in ('{"wrong": 1}', "not json", "[1]"):
        transport(ready, reply(content))
        with pytest.raises(providers.InvalidOutput):
            call(conn)
    assert usage.spent(conn, provider="fireworks") == pytest.approx(4 * 0.0002)


def test_a_call_that_could_cross_the_cap_never_leaves(conn, ready):
    ready.setenv("RICHARD_MONTHLY_CAP_USD", "0.002")
    calls = transport(ready, reply('{"label": "x"}'))
    with pytest.raises(providers.BudgetExceeded):
        call(conn, max_tokens=4000)
    assert calls == [] and usage.spent(conn, provider="fireworks") == 0


@pytest.mark.parametrize("failure", ["server", "timeout", "no_usage"])
def test_an_ambiguous_charge_stays_reserved_and_is_not_retried(conn, ready, failure):
    def handler(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(500 if failure == "server" else 200, json={})

    calls = transport(ready, handler)
    meta = {}
    with pytest.raises(providers.ProviderUnavailable, match="unknown"):
        call(conn, meta)
    assert len(calls) == 1 and meta["unknown_cost"] is True
    assert usage.unknown_charges(conn, provider="fireworks") == 1
    assert usage.spent(conn, provider="fireworks") == pytest.approx(meta["estimated_max_usd"])


@pytest.mark.parametrize("status", [400, 401, 429])
def test_a_rejected_request_costs_nothing(conn, ready, status):
    calls = transport(ready, lambda request: httpx.Response(status, json={}))
    with pytest.raises(providers.ProviderUnavailable):
        call(conn)
    assert (
        len(calls) == 1
        and usage.spent(conn, provider="fireworks") == 0
        and usage.unknown_charges(conn, provider="fireworks") == 0
    )


@pytest.mark.parametrize(
    ("change", "value"),
    [
        ("FIREWORKS_API_KEY", ""),
        ("RICHARD_FIREWORKS_MODEL_CONVERSATION", "gpt-4"),
        ("RICHARD_FIREWORKS_INPUT_USD_PER_M", ""),
        ("RICHARD_FIREWORKS_OUTPUT_USD_PER_M", "nan"),
        ("RICHARD_FIREWORKS_RATES_CHECKED_ON", "2026-01-01"),
        ("RICHARD_FIREWORKS_RATES_CHECKED_ON", "2027-06-01"),
        ("RICHARD_MONTHLY_CAP_USD", "0"),
    ],
)
def test_nothing_is_called_until_fully_configured(conn, ready, change, value):
    ready.setenv(change, value)
    calls = transport(ready, reply('{"label": "x"}'))
    with pytest.raises(providers.ProviderUnavailable, match="Missing"):
        call(conn)
    assert calls == []


def test_external_processing_off_or_sample_means_no_call(conn, ready):
    calls = transport(ready, reply('{"label": "x"}'))
    settings_store.update(conn, {"external_processing": False})
    conn.commit()
    with pytest.raises(providers.ProviderUnavailable, match="turned off"):
        call(conn)
    with db.connect("sample") as sample, pytest.raises(providers.ProviderUnavailable, match="sample"):
        call(sample)
    assert calls == []


def test_preview_sends_nothing_and_settings_hide_the_key(client, conn, ready):
    calls = transport(ready, reply('{"label": "x"}'))
    shown = providers.preview("conversation", "Label it.", {"text": "hi"}, SCHEMA, 100)
    assert shown["estimated_max_usd"] > 0 and shown["request"]["max_tokens"] == 100 and calls == []
    settings = client.get("/api/v1/settings")
    status = settings.json()["providers"]["fireworks"]
    assert status["configured"] and status["enabled"] and status["rates"]["output_per_m"] == 2.0
    assert "test-key-not-real" not in settings.text
    report = client.get("/api/v1/usage").json()
    assert report["monthly_cap_usd"] == 1 and report["remaining_usd"] == 1 and report["entries"] == []
