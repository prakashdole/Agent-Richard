"""The fetch guard and link canonicalisation."""

import socket

import httpx
import pytest

from server import config, net
from server.intel.urls import canonical, publisher


@pytest.fixture
def online(monkeypatch):
    monkeypatch.setenv("RICHARD_OFFLINE", "0")
    return monkeypatch


def mock(monkeypatch, handler):
    monkeypatch.setattr(net, "_transport", httpx.MockTransport(handler))


def test_offline_never_touches_the_network():
    with pytest.raises(net.Offline):
        net.fetch("https://api.github.com/repos")


@pytest.mark.parametrize(
    "url",
    [
        "http://api.github.com/x",
        "https://evil.example/x",
        "https://user:pw@api.github.com/x",
        "https://api.github.com:8443/x",
        "file:///etc/passwd",
        "https://api.github.com/a b",
    ],
)
def test_only_https_on_the_allowlist(online, url):
    mock(online, lambda request: httpx.Response(200))
    with pytest.raises(net.Blocked):
        net.fetch(url)


@pytest.mark.parametrize("host", ["www.instagram.com", "instagr.am", "ig.me"])
def test_instagram_is_refused_even_as_a_public_fetch(online, host):
    with pytest.raises(net.Blocked):
        net.check_url(f"https://{host}/p/x", public=True)
    with pytest.raises(ValueError, match="Instagram"):
        canonical(f"https://{host}/p/x")


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.5", "192.168.1.2", "169.254.169.254", "::1", "0.0.0.0"]
)
def test_private_addresses_are_refused(online, address):
    online.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (address, 443))])
    with pytest.raises(net.Blocked):
        net.fetch("https://innocent.example/x", public=True)


def test_redirects_are_checked_and_drop_credentials_across_hosts(online):
    seen = []

    def handler(request):
        seen.append((request.url.host, request.headers.get("authorization")))
        if request.url.host == "api.github.com":
            return httpx.Response(302, headers={"location": "https://raw.githubusercontent.com/a"})
        return httpx.Response(200, content=b'{"ok": true}', headers={"content-type": "application/json"})

    mock(online, handler)
    result = net.fetch("https://api.github.com/x", headers={"Authorization": "Bearer t"})
    assert result.json == {"ok": True} and result.status == 200
    assert seen == [("api.github.com", "Bearer t"), ("raw.githubusercontent.com", None)]
    mock(online, lambda r: httpx.Response(302, headers={"location": "http://api.github.com/x"}))
    with pytest.raises(net.Blocked):
        net.fetch("https://api.github.com/x")
    mock(online, lambda r: httpx.Response(302, headers={"location": str(r.url)}))
    with pytest.raises(net.NetError, match="too many"):
        net.fetch("https://api.github.com/x")


def test_size_limit_and_transport_errors(online):
    mock(online, lambda r: httpx.Response(200, content=b"x" * 2000))
    with pytest.raises(net.NetError, match="size limit"):
        net.fetch("https://api.github.com/x", max_bytes=1000)

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    mock(online, slow)
    with pytest.raises(net.NetError) as error:
        net.fetch("https://api.github.com/x")
    assert error.value.code == "timeout"


def test_canonical_links():
    assert canonical("https://Example.org/a/?utm_source=x&b=2&a=1#frag") == "https://example.org/a?a=1&b=2"
    assert canonical("https://www.arxiv.org/pdf/2612.00001v2.pdf") == "https://arxiv.org/abs/2612.00001"
    assert canonical("https://www.github.com/a/b/") == "https://github.com/a/b"
    for bad in ("http://example.org", "https://localhost/a", "https://10.0.0.1/a", "https://a.internal/x",
                "https://example.org/x?api_key=123", "javascript:alert(1)", "https://u@example.org/"):  # fmt: skip
        with pytest.raises(ValueError):
            canonical(bad)
    assert publisher("https://github.com/Org/repo/x") == "github.com/org"
    assert publisher("https://www.openai.com/index/a") == "openai.com"


def test_dotenv_never_overrides_the_environment(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text('# comment\nRICHARD_PORT=9001\nRICHARD_HOST="127.0.0.1" \nEMPTY=\nexport NAME=a # note\n')
    monkeypatch.setenv("RICHARD_PORT", "8791")
    for name in ("RICHARD_HOST", "NAME", "EMPTY"):
        monkeypatch.delenv(name, raising=False)
    config.load_dotenv(path)
    assert config.env("RICHARD_PORT") == "8791" and config.env("NAME") == "a" and config.env("EMPTY") == ""
    monkeypatch.delenv("NAME")
    monkeypatch.delenv("RICHARD_HOST")
