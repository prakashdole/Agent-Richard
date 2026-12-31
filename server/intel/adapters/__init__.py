"""Source adapters. `fetch(ctx)` does the network read; `parse_*` functions are pure and tested
against recorded payloads. Adapters never touch the database."""

from dataclasses import dataclass, field
from datetime import datetime

from server import net


@dataclass
class Item:
    native_id: str
    url: str
    title: str
    summary: str | None = None
    author: str | None = None
    published_at: str | None = None
    platform: str = "web"
    item_type: str = "post"  # post | announcement | paper | model | release | repo | manual
    engagement: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)


@dataclass
class Batch:
    items: list[Item] = field(default_factory=list)
    repos: list[dict] = field(default_factory=list)
    releases: list[dict] = field(default_factory=list)
    prices: list[dict] = field(default_factory=list)
    bench_models: list[dict] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)
    # Where the next fetch should continue from; stored only with the items it covers.
    cursors: dict[str, str] = field(default_factory=dict)
    # A failure after part of the data arrived: the part is kept and the failure recorded.
    error: "SourceError | None" = None

    def count(self) -> int:
        return len(self.items) + len(self.repos) + len(self.releases) + len(self.prices) + len(self.results)


class SourceError(Exception):
    def __init__(self, message: str, code: str, retryable: bool = True, retry_after: int | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class Context:
    source: dict
    config: dict
    now: datetime
    watched: list[dict] = field(default_factory=list)  # company rows
    used_models: list[str] = field(default_factory=list)
    x_queries: list[str] = field(default_factory=list)
    requests: int = 0
    meter: object | None = None  # spending control, set only for paid sources

    def get(self, url: str, **kwargs) -> net.FetchResult:
        self.requests += 1
        try:
            result = net.fetch(url, **kwargs)
        except net.Offline as error:
            raise SourceError(error.message, "offline", retryable=False) from None
        except net.Blocked as error:
            raise SourceError(error.message, "blocked", retryable=False) from None
        except net.NetError as error:
            raise SourceError(error.message, error.code) from None
        check_status(result, self.now)
        return result


def retry_after_seconds(headers: dict[str, str], now: datetime) -> int | None:
    value = headers.get("retry-after", "")
    if value.isdigit():
        return int(value)
    reset = headers.get("x-ratelimit-reset", "")
    if reset.isdigit():
        number = int(float(reset))
        # GitHub sends an epoch time, Reddit seconds-from-now.
        return max(0, number - int(now.timestamp())) if number > 10_000_000 else number
    return None


def check_status(result: net.FetchResult, now: datetime) -> None:
    status = result.status
    if status == 200:
        return
    limited = status == 429 or (status == 403 and result.headers.get("x-ratelimit-remaining") == "0")
    if limited:
        raise SourceError(
            "The source's rate limit was reached. Richard will try again later.",
            "rate_limited",
            retry_after=retry_after_seconds(result.headers, now) or 900,
        )
    if status in (401, 403):
        raise SourceError(f"The source refused the request (HTTP {status}).", "refused", retryable=False)
    if status >= 500:
        raise SourceError(f"The source had a server error (HTTP {status}).", "server_error")
    raise SourceError(f"The source answered HTTP {status}.", "http_error", retryable=False)


def require_json(result: net.FetchResult, kind: type = dict):
    payload = result.json
    if not isinstance(payload, kind):
        raise SourceError("The source sent an unexpected format.", "format", retryable=False)
    return payload
