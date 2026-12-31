"""Price history, changes, cheapest providers and the self-hosting estimate."""

import sqlite3
from datetime import timedelta

from server import clock
from server.intel.group import normal_model

KEY = "coalesce(model_name,''), provider, kind, coalesce(gpu,'')"
LATEST = (
    "SELECT * FROM (SELECT *, row_number() OVER (PARTITION BY "
    f"{KEY} ORDER BY observed_at DESC, id DESC) AS position FROM prices) WHERE position=1"
)


def point(row: sqlite3.Row) -> dict:
    keys = (
        "id", "model_id", "model_name", "provider", "kind", "price", "currency", "unit", "gpu",
        "observed_at", "source_url", "source_name",
    )  # fmt: skip
    return {k: row[k] for k in keys}


def _filters(conn, model, provider, kind, gpu=None) -> tuple[list[str], list]:
    where, params = [], []
    if model:
        name = conn.execute("SELECT name FROM models WHERE id=?", (model,)).fetchone()
        where.append("(model_id=? OR model_name=? COLLATE NOCASE)")
        params += [model, name[0] if name else model]
    if provider:
        where.append("provider LIKE ?")
        params.append(f"%{provider}%")
    if kind:
        where.append("kind=?")
        params.append(kind)
    if gpu:
        where.append("gpu=?")
        params.append(gpu)
    return where, params


def current(conn, *, model=None, provider=None, kind=None, gpu=None, limit=50, offset=0):
    where, params = _filters(conn, model, provider, kind, gpu)
    clause = (" AND " + " AND ".join(where)) if where else ""
    query = LATEST + clause
    total = conn.execute(f"SELECT count(*) FROM ({query})", params).fetchone()[0]
    rows = conn.execute(
        f"{query} ORDER BY coalesce(model_name, gpu), kind, price, provider LIMIT ? OFFSET ?",
        (*params, limit, offset),
    )
    return [point(r) for r in rows], total


def history(conn, *, model=None, provider=None, kind=None, gpu=None, limit=1000) -> list[dict]:
    where, params = _filters(conn, model, provider, kind, gpu)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    rows = conn.execute(
        f"SELECT * FROM prices {clause} ORDER BY observed_at DESC, id DESC LIMIT ?", (*params, limit)
    ).fetchall()
    return [point(r) for r in reversed(rows)]


def changes(conn: sqlite3.Connection, days: int = 30, start: str | None = None) -> list[dict]:
    """Every recorded change inside the window, newest first."""
    since = start or clock.iso(clock.now() - timedelta(days=days))
    rows = conn.execute(
        "SELECT * FROM (SELECT model_name, provider, kind, gpu, price, observed_at, source_url, "
        f"lag(price) OVER (PARTITION BY {KEY} ORDER BY observed_at, id) AS old FROM prices) "
        "WHERE old IS NOT NULL AND old != price AND observed_at >= ? ORDER BY observed_at DESC LIMIT 500",
        (since,),
    )
    return [
        {
            "key": "|".join(str(r[k] or "") for k in ("model_name", "provider", "kind", "gpu")),
            "model_name": r["model_name"] or r["gpu"],
            "provider": r["provider"],
            "kind": r["kind"],
            "old_price": r["old"],
            "new_price": r["price"],
            "change_pct": round((r["price"] - r["old"]) / r["old"] * 100, 2),
            "observed_at": r["observed_at"],
            "source_url": r["source_url"],
        }
        for r in rows
    ]


def cheapest(conn: sqlite3.Connection, model: str) -> list[dict]:
    """Current price of one model at every provider, cheapest first within each kind."""
    points, _ = current(conn, model=model, limit=500)
    if not points:
        key = normal_model(model)
        points, _ = current(conn, limit=5000)
        points = [p for p in points if p["model_name"] and normal_model(p["model_name"]) == key]
    order = {"input": 0, "output": 1, "cached_input": 2}
    return sorted(points, key=lambda p: (order.get(p["kind"], 9), p["price"], p["provider"]))


def api_offers(conn: sqlite3.Connection, model: str | None, limit: int = 5) -> list[dict]:
    if not model:
        return []
    by_provider: dict[tuple[str, str], dict] = {}
    for p in cheapest(conn, model):
        by_provider.setdefault((p["provider"], p["model_name"]), {})[p["kind"]] = p
    offers = [
        {
            "provider": provider,
            "model_name": name,
            "blended_per_1m": round((3 * kinds["input"]["price"] + kinds["output"]["price"]) / 4, 4),
            "source_url": kinds["output"]["source_url"],
        }
        for (provider, name), kinds in by_provider.items()
        if "input" in kinds and "output" in kinds
    ]
    return sorted(offers, key=lambda o: o["blended_per_1m"])[:limit]


def selfhost_estimate(
    conn: sqlite3.Connection, *, gpu_hourly_usd: float, aggregate_tps: float, utilisation: float,
    model_name: str | None = None,
) -> dict:  # fmt: skip
    tokens_per_hour = aggregate_tps * 3600 * utilisation
    cost = gpu_hourly_usd / tokens_per_hour * 1_000_000
    return {
        "steps": [
            {
                "label": "Tokens produced per hour",
                "formula": f"{aggregate_tps:g} tokens/s × 3600 × {utilisation:g} utilisation",
                "value": round(tokens_per_hour, 2),
                "unit": "tokens/hour",
            },
            {
                "label": "Cost per 1M tokens",
                "formula": f"${gpu_hourly_usd:g} per hour ÷ {tokens_per_hour:,.0f} tokens × 1,000,000",
                "value": round(cost, 6),
                "unit": "USD per 1M tokens",
            },
        ],
        "cost_per_1m_usd": round(cost, 6),
        "api_comparison": api_offers(conn, model_name),
        "caveats": [
            "This is a calculation from your inputs, not a measurement.",
            "Utilisation is your estimate of how busy the GPU stays; idle hours still cost money.",
            "Engineering time, storage, networking and redundancy are not included.",
            "API prices are blended as (3 × input + output) ÷ 4; your input to output ratio may differ.",
        ],
    }
