"""The only door to the network: https, public addresses, bounded size, honours offline mode.

Hosts on the allowlist are the fixed providers Richard reads. `public=True` allows any
other public host (used once for a pasted link's title). Redirects are followed by hand so
every hop passes the same checks; TLS certificate verification covers DNS rebinding.
"""

import ipaddress
import json as jsonlib
import re
import socket
from dataclasses import dataclass
from functools import cached_property
from urllib.parse import urljoin, urlsplit

import httpx

from server import config

USER_AGENT = "Richard/2 (private single-user research reader)"
ALLOWED_HOSTS = {
    "api.github.com",
    "raw.githubusercontent.com",
    "github.com",
    "rss.arxiv.org",
    "export.arxiv.org",
    "arxiv.org",
    "huggingface.co",
    "api2.openreview.net",
    "openrouter.ai",
    "hn.algolia.com",
    "www.reddit.com",
    "oauth.reddit.com",
    "api.x.com",
    "www.youtube.com",
    "openai.com",
    "deepmind.google",
    "research.google",
    "blog.google",
    "engineering.fb.com",
    "developer.nvidia.com",
    "blogs.nvidia.com",
    "www.microsoft.com",
    "pytorch.org",
    "blog.vllm.ai",
    "vllm.ai",
    "www.lmsys.org",
    "lmsys.org",
    "rocm.blogs.amd.com",
    "mistral.ai",
    "simonwillison.net",
    "lilianweng.github.io",
    "www.interconnects.ai",
    "magazine.sebastianraschka.com",
    "karpathy.bearblog.dev",
    "epoch.ai",
    "prices.azure.com",
}
BLOCKED_HOSTS = re.compile(r"(^|\.)(instagram\.com|instagr\.am|ig\.me)$")
# Tests set this to an httpx.MockTransport. Production leaves it None.
_transport: httpx.BaseTransport | None = None


class NetError(Exception):
    code = "network"

    def __init__(self, message: str, code: str | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after
        if code:
            self.code = code


class Offline(NetError):
    code = "offline"


class Blocked(NetError):
    code = "blocked"


@dataclass
class FetchResult:
    status: int
    headers: dict[str, str]
    content: bytes
    url: str

    @property
    def text(self) -> str:
        match = re.search(r"charset=([\w-]+)", self.headers.get("content-type", ""))
        try:
            return self.content.decode(match[1] if match else "utf-8", errors="replace")
        except LookupError:
            return self.content.decode("utf-8", errors="replace")

    @cached_property
    def json(self):
        try:
            return jsonlib.loads(self.content)
        except (ValueError, UnicodeDecodeError, RecursionError):
            return None


def _public_addresses(host: str) -> None:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        raise NetError("The host could not be found.", code="dns") from None
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        if not address.is_global or address.is_multicast:
            raise Blocked("The host resolves to a private address.")


def check_url(url: str, *, public: bool = False) -> str:
    """Validate a URL for fetching and return its host."""
    if not isinstance(url, str) or len(url) > 2048 or re.search(r"[\s\\\x00-\x1f]", url):
        raise Blocked("Use a plain https link.")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port
    except ValueError:
        raise Blocked("Use a plain https link.") from None
    if parts.scheme != "https" or not host or parts.username or parts.password or port not in (None, 443):
        raise Blocked("Only https links without credentials are fetched.")
    if BLOCKED_HOSTS.search(host):
        raise Blocked("This source is excluded.")
    if host not in ALLOWED_HOSTS and not public:
        raise Blocked("This host is not on the fetch allowlist.")
    return host


def fetch(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
    max_bytes: int = 5_000_000,
    method: str = "GET",
    data: dict | None = None,
    auth: tuple[str, str] | None = None,
    public: bool = False,
    max_redirects: int = 4,
) -> FetchResult:
    """One bounded request. Returns any HTTP status; raises NetError for transport failures."""
    if config.load().offline:
        raise Offline("Richard is in offline mode, so nothing was fetched.")
    send = {"User-Agent": USER_AGENT, "Accept": "*/*", **(headers or {})}
    for _ in range(max_redirects + 1):
        host = check_url(url, public=public)
        if _transport is None:
            _public_addresses(host)
        try:
            with (
                httpx.Client(timeout=timeout, trust_env=False, transport=_transport) as client,
                client.stream(method, url, headers=send, data=data, auth=auth) as response,
            ):
                if response.status_code in (301, 302, 303, 307, 308) and "location" in response.headers:
                    target = urljoin(url, response.headers["location"])
                    if urlsplit(target).hostname != host:
                        # Never forward credentials to another host.
                        send.pop("Authorization", None)
                        auth = None
                    url = target
                    continue
                body = bytearray()
                for chunk in response.iter_bytes(65536):
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise NetError("The response is larger than the size limit.", code="too_large")
                return FetchResult(
                    response.status_code,
                    {key.lower(): value for key, value in response.headers.items()},
                    bytes(body),
                    url,
                )
        except httpx.TimeoutException:
            raise NetError("The source took too long to answer.", code="timeout") from None
        except httpx.HTTPError:
            raise NetError("The source could not be reached.", code="network") from None
    raise NetError("The source redirected too many times.", code="redirects")
