"""Spending ledger: reserve the worst case before a paid call, reconcile after."""

import sqlite3

from server import clock
from server.ids import new_id


def month() -> str:
    return clock.now().strftime("%Y-%m")


def spent(conn: sqlite3.Connection, period: str | None = None, *, provider: str) -> float:
    """One provider's month: actual cost where known, else the full reservation."""
    row = conn.execute(
        "SELECT coalesce(sum(coalesce(actual_usd, reserved_usd)), 0) FROM usage_ledger "
        "WHERE provider=? AND created_at LIKE ?",
        (provider, (period or month()) + "%"),
    ).fetchone()
    return round(row[0], 8)


def unknown_charges(conn: sqlite3.Connection, *, provider: str) -> int:
    return conn.execute(
        "SELECT count(*) FROM usage_ledger WHERE provider=? AND unknown_cost=1 AND created_at LIKE ?",
        (provider, month() + "%"),
    ).fetchone()[0]


def reserve_many(
    conn: sqlite3.Connection,
    *,
    provider: str,
    model: str,
    task: str,
    amounts: list[float],
    cap: float,
    request_id: str,
) -> list[str] | None:
    """Atomically reserve every amount, or none when together they would cross the provider's cap.

    Commits: a reservation must survive whatever happens to the request that follows.
    """
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if spent(conn, provider=provider) + sum(amounts) > cap + 1e-12:
            conn.rollback()
            return None
        entries = []
        for amount in amounts:
            entry = new_id("use")
            conn.execute(
                "INSERT INTO usage_ledger(id, provider, model, task, reserved_usd, unknown_cost, request_id, "
                "created_at) VALUES (?,?,?,?,?,1,?,?)",
                (entry, provider, model, task, amount, request_id, clock.now_iso()),
            )
            entries.append(entry)
        conn.commit()
        return entries
    except sqlite3.Error:
        conn.rollback()
        raise


def reserve(
    conn: sqlite3.Connection,
    *,
    provider: str,
    model: str,
    task: str,
    amount: float,
    cap: float,
    request_id: str,
) -> str | None:
    entries = reserve_many(
        conn, provider=provider, model=model, task=task, amounts=[amount], cap=cap, request_id=request_id
    )
    return entries[0] if entries else None


def settle(
    conn: sqlite3.Connection,
    entry: str,
    *,
    actual: float,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    posts_read: int | None = None,
) -> None:
    conn.execute(
        "UPDATE usage_ledger SET actual_usd=?, input_tokens=?, output_tokens=?, posts_read=?, unknown_cost=0 "
        "WHERE id=?",
        (actual, input_tokens, output_tokens, posts_read, entry),
    )
    conn.commit()


def release(conn: sqlite3.Connection, entries: list[str]) -> None:
    """Remove reservations for calls that were never sent. Settled rows stay."""
    for entry in entries:
        conn.execute("DELETE FROM usage_ledger WHERE id=? AND actual_usd IS NULL", (entry,))
    conn.commit()


def report(conn: sqlite3.Connection, caps: dict[str, float]) -> dict:
    """Totals across paid providers, each provider against its own cap, and request counts."""
    today = clock.now().date().isoformat()
    requests = {
        key.split(":", 2)[2]: int(value)
        for key, value in conn.execute(
            "SELECT key, value FROM app_state WHERE key LIKE ?", (f"requests:{today}:%",)
        )
    }
    sources = [
        {
            "source_id": row["id"],
            "name": row["name"],
            "requests_today": requests.get(row["id"], 0),
            "last_attempt_at": row["last_attempt_at"],
        }
        for row in conn.execute("SELECT id, name, last_attempt_at FROM sources ORDER BY name")
    ]
    providers = {}
    for name, cap in caps.items():
        used = spent(conn, provider=name)
        providers[name] = {
            "spent_usd": used,
            "monthly_cap_usd": cap,
            "remaining_usd": round(max(0.0, cap - used), 8),
            "unknown_charges": unknown_charges(conn, provider=name),
        }
    entries = [
        {**dict(row), "unknown_cost": bool(row["unknown_cost"])}
        for row in conn.execute(
            "SELECT id, provider, model, task, input_tokens, output_tokens, posts_read, reserved_usd, "
            "actual_usd, unknown_cost, created_at FROM usage_ledger ORDER BY created_at DESC, id DESC LIMIT 100"
        )
    ]
    totals = {
        key: round(sum(p[key] for p in providers.values()), 8)
        for key in ("spent_usd", "monthly_cap_usd", "remaining_usd", "unknown_charges")
    }
    totals["unknown_charges"] = int(totals["unknown_charges"])
    return {"month": month(), **totals, "providers": providers, "entries": entries, "sources": sources}


def count_requests(conn: sqlite3.Connection, source_id: str, number: int) -> None:
    """Tally HTTP requests per source per day, shown under API usage."""
    if number <= 0:
        return
    today = clock.now().date().isoformat()
    conn.execute(
        "INSERT INTO app_state(key, value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=CAST(value AS INTEGER) + ?",
        (f"requests:{today}:{source_id}", number, number),
    )
    conn.execute("DELETE FROM app_state WHERE key LIKE 'requests:%' AND key < ?", (f"requests:{today}",))
