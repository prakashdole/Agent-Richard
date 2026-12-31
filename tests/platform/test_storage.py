"""Migrations, file modes, workspace separation and idempotency."""

import sqlite3
import stat

import pytest

from server import db


def test_migrations_from_empty_are_recorded_once(tmp_path):
    conn = db.open_path(tmp_path / "fresh.db")
    first = db.migrate(conn)
    assert first[:2] == ["0001_core", "0002_intel"]
    assert db.migrate(conn) == []
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for name in ("settings", "jobs", "marks", "developments", "prices", "search_map", "schema_migrations"):
        assert name in tables
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_failed_migration_leaves_no_partial_schema(tmp_path):
    scripts = tmp_path / "m"
    scripts.mkdir()
    (scripts / "0001_bad.sql").write_text("CREATE TABLE a(x); CREATE TABLE a(x);")
    conn = db.open_path(tmp_path / "bad.db")
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        db.migrate(conn, scripts)
    assert not conn.execute("SELECT name FROM sqlite_master WHERE name='a'").fetchone()
    assert conn.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 0


def test_database_files_are_private(conn, richard_env):
    assert stat.S_IMODE((richard_env / "owner.db").stat().st_mode) == 0o600


def test_workspaces_are_separate(client):
    note = {"entity_type": "development", "entity_id": "d1", "body": "owner only"}
    assert client.post("/api/v1/notes", json=note).status_code == 201
    sample = client.get("/api/v1/notes?entity_id=d1", headers={"X-Richard-Workspace": "sample"})
    assert sample.status_code == 200
    assert all(n["body"] != "owner only" for n in sample.json()["items"])
    assert client.get("/api/v1/notes?entity_id=d1").json()["total"] == 1
    assert (
        client.get("/api/v1/settings", headers={"X-Richard-Workspace": "sample"}).json()["workspace"]
        == "sample"
    )


def test_idempotency_replays_and_detects_conflicts(client):
    note = {"entity_type": "development", "entity_id": "d1", "body": "once"}
    key = {"Idempotency-Key": "abc-1"}
    first = client.post("/api/v1/notes", json=note, headers=key)
    again = client.post("/api/v1/notes", json=note, headers=key)
    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()
    assert again.headers["idempotent-replay"] == "true"
    assert client.get("/api/v1/notes").json()["total"] == 1
    conflict = client.post("/api/v1/visit", headers=key)
    assert conflict.status_code == 409 and conflict.json()["code"] == "conflict"
    other_workspace = client.post(
        "/api/v1/notes", json=note, headers={**key, "X-Richard-Workspace": "sample"}
    )
    assert other_workspace.status_code == 201 and other_workspace.json()["id"] != first.json()["id"]


def test_failed_requests_roll_back(client, monkeypatch):
    from server import search

    def boom(*args):
        raise RuntimeError("index down")

    monkeypatch.setattr(search, "upsert", boom)
    response = client.post(
        "/api/v1/notes", json={"entity_type": "development", "entity_id": "d1", "body": "x"}
    )
    assert response.status_code == 500
    monkeypatch.undo()
    conn = db.connect("owner")
    assert conn.execute("SELECT count(*) FROM notes").fetchone()[0] == 0


def test_pasted_text_is_never_kept_for_replay(client, conn):
    pasted = "You said:\nmy private question about kernels\nChatGPT said:\nan answer"
    response = client.post(
        "/api/v1/imports/preview", json={"text": pasted}, headers={"Idempotency-Key": "p1"}
    )
    assert response.status_code == 200
    assert conn.execute("SELECT count(*) FROM idempotency").fetchone()[0] == 0


def test_delete_drops_stored_replays(client, conn):
    note = {"entity_type": "development", "entity_id": "d", "body": "quoted words"}
    client.post("/api/v1/notes", json=note, headers={"Idempotency-Key": "n1"})
    client.post("/api/v1/delete", json={"scope": "activities", "confirm": "DELETE"})
    stored = [r[0] for r in conn.execute("SELECT response_json FROM idempotency")]
    assert not any("quoted words" in text for text in stored)
