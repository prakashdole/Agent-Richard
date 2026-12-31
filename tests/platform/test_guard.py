"""Loopback-only guard, security headers, error shape and SPA serving."""

import pytest
from fastapi.testclient import TestClient

from server.app import create_app

API = "/api/v1/health"


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Richard": "0"},
        {"host": "evil.example"},
        {"host": "127.0.0.1.evil.example"},
        {"origin": "https://evil.example"},
        {"sec-fetch-site": "cross-site"},
        {"origin": "http://localhost:5180"},  # foreign origin without the browser's same-origin statement
    ],
)
def test_refused(client, headers):
    response = client.get(API, headers=headers)
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == "local_only" and body["request_id"] and body["retryable"] is False


def test_missing_header_is_refused(richard_env):
    bare = TestClient(create_app(), base_url="http://127.0.0.1:8787")
    assert bare.get(API).status_code == 403
    assert bare.get("/api/v1/openapi.json").status_code == 403


def test_allowed_origins_and_headers(client):
    for headers in (
        {},
        {"origin": "http://127.0.0.1:8787"},
        {"origin": "http://localhost:5180", "sec-fetch-site": "same-origin"},  # Vite proxy
    ):
        response = client.get(API, headers=headers)
        assert response.status_code == 200, headers
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"


def test_error_shapes(client):
    missing = client.get("/api/v1/nothing-here")
    assert missing.status_code == 404 and missing.json()["code"] == "not_found"
    invalid = client.post("/api/v1/marks", json={"entity_type": "Bad Type", "entity_id": "x"})
    assert invalid.status_code == 422
    assert "entity_type" in invalid.json()["fields"]
    bad_workspace = client.get(API, headers={"X-Richard-Workspace": "other"})
    assert bad_workspace.status_code == 400 and bad_workspace.json()["code"] == "bad_workspace"


def test_body_limit(client):
    response = client.post("/api/v1/notes", content=b"x" * (10 * 1024 * 1024 + 1))
    assert response.status_code == 413 and response.json()["code"] == "too_large"


def test_unhandled_error_is_safe(client, monkeypatch, caplog):
    from server import settings_store

    def boom(_conn):
        raise RuntimeError("secret conversation text")

    monkeypatch.setattr(settings_store, "get", boom)
    response = client.get("/api/v1/settings")
    assert response.status_code == 500 and response.json()["code"] == "internal"
    assert "secret conversation text" not in response.text
    assert "secret conversation text" not in caplog.text


def test_spa_fallback_and_missing_assets(richard_env, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root></div>")
    (dist / "assets" / "app.js").write_text("1")
    (tmp_path / "secret.txt").write_text("nope")
    site = TestClient(create_app(dist), base_url="http://127.0.0.1:8787")
    for route in ("/", "/ai/d/dev_1", "/me/conversations/cnv_1"):
        response = site.get(route)
        assert response.status_code == 200 and "root" in response.text, route
    asset = site.get("/assets/app.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
    assert site.get("/assets/missing.js").status_code == 404
    assert site.get("/assets/missing").status_code == 404
    assert site.get("/favicon.ico").status_code == 404
    assert "nope" not in site.get("/..%2fsecret.txt").text


def test_remote_bind_is_refused_without_secret(monkeypatch):
    from server.__main__ import main

    monkeypatch.setenv("RICHARD_HOST", "0.0.0.0")
    monkeypatch.setattr("server.__main__.config.load_dotenv", lambda: None)
    with pytest.raises(SystemExit, match="Refusing"):
        main([])
    monkeypatch.setenv("RICHARD_ALLOW_REMOTE", "1")
    with pytest.raises(SystemExit, match="Refusing"):
        main([])


def test_remote_mode_needs_the_secret(client, monkeypatch):
    monkeypatch.setenv("RICHARD_HOST", "0.0.0.0")
    monkeypatch.setenv("RICHARD_ALLOW_REMOTE", "1")
    monkeypatch.setenv("RICHARD_SESSION_SECRET", "a-long-session-secret")
    host = {"host": "richard.lan:8787"}
    assert client.get(API, headers=host).status_code == 403
    assert client.get(API, headers=host, auth=("me", "wrong")).status_code == 403
    assert client.get(API, headers=host, auth=("me", "a-long-session-secret")).status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/imports/preview",
        "/api/v1/imports/imp_1/analyse-external",
        "/api/v1/imports/upload?name=conversations.zip",
        "/api/v1/imports/index/imp_1",
        "/api/v1/imports/index/imp_1/confirm",
        "/api/v1/export",
    ],
)
def test_private_responses_are_never_stored_for_replay(client, conn, path):
    body = {
        "text": "You said:\nmy private words\nChatGPT said:\nan answer",
        "passphrase": "long enough words",
    }
    client.post(path, json=body, headers={"Idempotency-Key": "private-1"})
    assert conn.execute("SELECT count(*) FROM idempotency").fetchone()[0] == 0


def test_only_the_upload_path_streams_past_the_body_limit(client, monkeypatch):
    from server.app import Guard

    read = []
    original = Guard._read_body

    async def spy(receive, headers, limit):
        read.append(limit)
        return await original(receive, headers, limit)

    monkeypatch.setattr(Guard, "_read_body", staticmethod(spy))
    large = b"x" * (12 * 1024 * 1024)
    upload = client.post("/api/v1/imports/upload?name=conversations.json", content=large)
    assert upload.status_code != 413 and read == []  # the guard never buffers it
    for path in (
        "/api/v1/notes",
        "/api/v1/imports/preview",
        "/api/v1/imports/uploads",
        "/api/v1/imports/upload/x",
    ):
        refused = client.post(path, content=large)
        assert refused.status_code == 413 and refused.json()["code"] == "too_large", path


@pytest.mark.parametrize(
    "headers",
    [{"X-Richard": "0"}, {"host": "evil.example"}, {"origin": "https://evil.example"},
     {"sec-fetch-site": "cross-site"}],
)  # fmt: skip
def test_the_upload_path_keeps_the_local_only_checks(client, headers):
    response = client.post("/api/v1/imports/upload?name=a.json", content=b"{}", headers=headers)
    assert response.status_code == 403 and response.json()["code"] == "local_only"
