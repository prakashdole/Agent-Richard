"""One clock. RICHARD_FAKE_NOW freezes it for tests and demos."""

import os
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "Asia/Kolkata"


def parse(value: str | None) -> datetime | None:
    """ISO 8601 or RFC 822 to an aware UTC datetime. Anything unreadable is None."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        try:
            moment = parsedate_to_datetime(text)
        except (TypeError, ValueError, OverflowError, IndexError):
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    try:
        return moment.astimezone(UTC)
    except (OverflowError, ValueError):
        return None


def now() -> datetime:
    fake = parse(os.environ.get("RICHARD_FAKE_NOW"))
    return fake or datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def now_iso() -> str:
    return iso(now())


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TZ)


def local_day(moment: datetime, tz: str | ZoneInfo) -> str:
    return moment.astimezone(zone(tz) if isinstance(tz, str) else tz).date().isoformat()


def tz(conn: sqlite3.Connection) -> ZoneInfo:
    from server import settings_store

    return zone(settings_store.value(conn, "timezone"))


def _bare_day(value: str | None) -> date | None:
    """A date with no time, such as "2026-12-31", else None."""
    text = (value or "").strip()
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _midnight(day: date, later: int, tz: ZoneInfo) -> datetime | None:
    """The UTC instant at which the day `later` days after `day` begins in `tz`."""
    try:
        return datetime.combine(day + timedelta(days=later), time.min, tzinfo=tz).astimezone(UTC)
    except OverflowError:
        return None


def bounds(date_from: str | None, date_to: str | None, tz: ZoneInfo) -> tuple[str | None, str | None]:
    """Inclusive UTC instants for `from` / `to`.

    A bare date is that whole calendar day in `tz`; a datetime stays exact (UTC if it names no
    offset). An unreadable or unrepresentable value gives no bound.
    """
    first, last = _bare_day(date_from), _bare_day(date_to)
    low = _midnight(first, 0, tz) if first else parse(date_from)
    high = parse(date_to)
    if last:
        following = _midnight(last, 1, tz)
        high = following - timedelta(seconds=1) if following else None
    return (iso(low) if low else None, iso(high) if high else None)


def day_of(value: str | None, tz: ZoneInfo) -> str | None:
    """The calendar day in `tz` of an instant; a bare date is already one."""
    if day := _bare_day(value):
        return day.isoformat()
    moment = parse(value)
    try:
        return local_day(moment, tz) if moment else None
    except OverflowError:
        return None
