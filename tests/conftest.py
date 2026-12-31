"""Shared fixtures: temporary data dir, offline, frozen clock, API client and a connection."""

import os

import pytest
from fastapi.testclient import TestClient

from server import db
from server.app import create_app

FAKE_NOW = "2026-12-31T06:30:00Z"  # 12:00 in Asia/Kolkata
BASE_URL = "http://127.0.0.1:8787"


@pytest.fixture(autouse=True)
def richard_env(request, tmp_path, monkeypatch):
    if "e2e" in request.path.parts:
        yield
        return
    for name in list(os.environ):
        if name.startswith(("RICHARD_", "FIREWORKS_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("RICHARD_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("RICHARD_OFFLINE", "1")
    monkeypatch.setenv("RICHARD_FAKE_NOW", FAKE_NOW)
    monkeypatch.setenv("RICHARD_BACKGROUND", "0")
    db.reset_cache()
    yield tmp_path / "data"
    db.reset_cache()


@pytest.fixture
def conn(richard_env):
    """Owner-workspace connection. Commit before the client should see your rows."""
    connection = db.connect("owner")
    yield connection
    connection.close()


@pytest.fixture
def client(richard_env):
    """TestClient with the X-Richard header. No background runner: use server.jobs.run_pending()."""
    return TestClient(create_app(), base_url=BASE_URL, headers={"X-Richard": "1"})
