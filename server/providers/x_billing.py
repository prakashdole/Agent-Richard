"""Spending control for X reads (decision D12). X bills every post it returns.

Nothing is sent without a token, a per-read rate checked within 31 days and a monthly X cap
above 0. Before a refresh the worst case (queries × 10 posts × rate) is reserved in the usage
ledger, one row per call; each row is settled with the posts actually returned. A charge that
cannot be ruled out stays reserved.

Price checked 2026-12-31: $0.005 per post read,
https://docs.x.com/x-api/getting-started/pricing
"""

import math
import sqlite3
from dataclasses import dataclass
from datetime import date
from uuid import uuid4

from server import clock, config, db, settings_store, usage
from server.intel import x_accounts

PROVIDER = "x"
MAX_RESULTS = 10
RATE_VALID_DAYS = 31


@dataclass
class Setup:
    token: bool
    rate: float | None
    checked_on: str | None
    cap: float
    missing: list[str]

    @property
    def configured(self) -> bool:
        return not self.missing


def _amount(name: str, limit: float) -> float | None:
    try:
        value = float(config.env(name))
    except ValueError:
        return None
    return value if math.isfinite(value) and 0 < value <= limit else None


def setup() -> Setup:
    token = bool(config.env("RICHARD_X_BEARER_TOKEN"))
    rate = _amount("RICHARD_X_USD_PER_POST_READ", 1)
    checked = config.env("RICHARD_X_RATES_CHECKED_ON")
    try:
        age = (clock.now().date() - date.fromisoformat(checked)).days
        current = -1 <= age <= RATE_VALID_DAYS
    except ValueError:
        checked, current = "", False
    cap = _amount("RICHARD_X_MONTHLY_CAP_USD", 10_000) or 0.0
    missing = []
    if not token:
        missing.append("RICHARD_X_BEARER_TOKEN")
    if rate is None:
        missing.append("a per-post read price (RICHARD_X_USD_PER_POST_READ)")
    if not current:
        missing.append(f"a price checked within {RATE_VALID_DAYS} days (RICHARD_X_RATES_CHECKED_ON)")
    if not cap:
        missing.append("a monthly cap above 0 (RICHARD_X_MONTHLY_CAP_USD)")
    return Setup(token, rate, checked or None, cap, missing)


def queries(conn: sqlite3.Connection) -> list[str]:
    """The searches one refresh runs."""
    chosen = settings_store.stored(conn)["x_queries"] or [x_accounts.TOPIC_QUERY]
    return chosen[: x_accounts.MAX_QUERIES]


def worst_case(count: int, cfg: Setup) -> float | None:
    return None if cfg.rate is None else round(count * MAX_RESULTS * cfg.rate, 8)


def blocker(conn: sqlite3.Connection) -> tuple[str, str] | None:
    """(source state, plain reason) when a refresh may not run, else None."""
    if db.workspace_name(conn) != "owner":
        return "not_configured", "The sample workspace never calls X."
    cfg = setup()
    if not cfg.configured:
        return "not_configured", "X will not run without " + ", ".join(cfg.missing) + "."
    amount = worst_case(len(queries(conn)), cfg)
    used = usage.spent(conn, provider=PROVIDER)
    if used + amount > cfg.cap + 1e-12:
        return "blocked", (
            f"A refresh can cost up to ${amount:.3f}, and ${used:.3f} of your ${cfg.cap:g} monthly X cap "
            "is already used or reserved."
        )
    return None


def status(conn: sqlite3.Connection) -> dict:
    """Settings.providers.x. It never includes the token."""
    cfg = setup()
    row = conn.execute("SELECT enabled FROM sources WHERE id='x'").fetchone()
    count = len(queries(conn))
    owner = db.workspace_name(conn) == "owner"
    return {
        "configured": cfg.configured,
        "enabled": bool(owner and cfg.configured and row and row[0]),
        "rates": {"usd_per_post_read": cfg.rate, "checked_on": cfg.checked_on},
        "monthly_cap_usd": cfg.cap,
        "spent_this_month_usd": usage.spent(conn, provider=PROVIDER),
        "unknown_charges": usage.unknown_charges(conn, provider=PROVIDER),
        "missing": cfg.missing,
        "queries": count,
        "max_usd_per_refresh": worst_case(count, cfg),
    }


class Refused(Exception):
    def __init__(self, state: str, reason: str):
        super().__init__(reason)
        self.state = state
        self.reason = reason


class Meter:
    """Ledger entries for the calls of one refresh. The adapter never sees the database."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.rate = 0.0

    def reserve(self, count: int) -> list[str]:
        """One reservation per call, all or none. Commits before anything is sent."""
        found = blocker(self.conn)
        if found:
            raise Refused(*found)
        cfg = setup()
        self.rate = cfg.rate
        entries = usage.reserve_many(
            self.conn,
            provider=PROVIDER,
            model="recent search",
            task="source refresh",
            amounts=[MAX_RESULTS * cfg.rate] * count,
            cap=cfg.cap,
            request_id=uuid4().hex,
        )
        if entries is None:
            raise Refused("blocked", f"This refresh would pass your ${cfg.cap:g} monthly X cap.")
        return entries

    def used(self, entry: str, posts: int) -> None:
        usage.settle(self.conn, entry, actual=round(posts * self.rate, 8), posts_read=posts)

    def not_charged(self, entry: str) -> None:
        usage.settle(self.conn, entry, actual=0.0, posts_read=0)

    def release(self, entries: list[str]) -> None:
        """Drop reservations for calls that were never sent."""
        usage.release(self.conn, entries)
