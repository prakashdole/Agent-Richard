"""Export, encrypted backup and restore round trip, and scoped deletion."""

import json

import pytest

from server import db

PASSPHRASE = "a long test passphrase"
MANUAL = {"url": "https://example.org/a-post", "title": "A post about speculative decoding", "note": "mine"}


def seed(client):
    assert client.post("/api/v1/intel/manual", json=MANUAL).status_code == 201
    client.patch("/api/v1/settings", json={"display_name": "Owner", "external_processing": True})
    activity = {"kind": "studied", "title": "Read about quantisation", "minutes": 30}
    assert client.post("/api/v1/activities", json=activity).status_code == 201


def count(client, path):
    return client.get(f"/api/v1{path}").json()["total"]


def test_export_holds_records_and_no_caches_or_secrets(client, monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-secret-value-123456")
    monkeypatch.setenv("RICHARD_GITHUB_TOKEN", "ghp_secretvalue1234567890")
    seed(client)
    response = client.get("/api/v1/export")
    assert response.headers["content-disposition"].startswith("attachment; filename=")
    document = response.json()
    assert document["workspace"] == "owner"
    tables = document["tables"]
    assert {"settings", "developments", "items", "notes", "activities", "search_entries"} <= set(tables)
    assert not {"idempotency", "jobs", "import_previews", "schema_migrations"} & set(tables)
    assert "fw-secret-value" not in response.text and "ghp_secretvalue" not in response.text


def test_encrypted_backup_restores_exactly(client):
    seed(client)
    archive = client.post("/api/v1/export", json={"passphrase": PASSPHRASE}).json()
    assert set(archive) == {"format", "version", "salt", "nonce", "body"}
    assert "speculative" not in json.dumps(archive)
    before = client.get("/api/v1/export").json()["tables"]
    client.post("/api/v1/delete", json={"scope": "all", "confirm": "DELETE"})
    assert count(client, "/intel/developments") == 0

    restore = {"archive": archive, "passphrase": PASSPHRASE, "confirm": "RESTORE"}
    wrong = client.post("/api/v1/restore", json=restore | {"passphrase": "not the passphrase"})
    assert wrong.status_code == 422 and count(client, "/intel/developments") == 0
    assert client.post("/api/v1/restore", json=restore | {"confirm": "yes"}).status_code == 422
    tampered = archive | {"body": archive["body"][:-8] + "AAAAAAA="}
    assert client.post("/api/v1/restore", json=restore | {"archive": tampered}).status_code == 422

    done = client.post("/api/v1/restore", json=restore)
    assert done.status_code == 200 and done.json()["affected"]["developments"] == 1
    assert count(client, "/intel/developments") == 1 and count(client, "/activities") == 1
    assert client.get("/api/v1/search?q=speculative").json()["total"] >= 1
    settings = client.get("/api/v1/settings").json()
    assert settings["display_name"] == "Owner"
    assert settings["external_processing"] is False  # never switched on by a restore
    after = client.get("/api/v1/export").json()["tables"]
    for table in ("developments", "items", "notes", "activities", "claims"):
        assert after[table] == before[table], table


def test_delete_scopes_report_what_went(client):
    seed(client)
    assert client.post("/api/v1/delete", json={"scope": "intel", "confirm": "no"}).status_code == 422
    assert client.post("/api/v1/delete", json={"scope": "everything", "confirm": "DELETE"}).status_code == 422

    activities = client.post("/api/v1/delete", json={"scope": "activities", "confirm": "DELETE"}).json()
    assert activities["affected"]["activities"] == 1
    assert count(client, "/activities") == 0 and count(client, "/intel/developments") == 1

    intel = client.post("/api/v1/delete", json={"scope": "intel", "confirm": "DELETE"}).json()["affected"]
    assert intel["developments"] == 1 and intel["items"] == 1 and intel["notes"] == 1
    assert count(client, "/intel/developments") == 0
    left = client.get("/api/v1/search?q=speculative").json()["items"]
    assert all(hit["entity_type"] == "concept" for hit in left)  # taxonomy entries are not intelligence
    assert client.get("/api/v1/settings").json()["display_name"] == "Owner"
    assert count(client, "/intel/watchlists") == 1 and count(client, "/intel/companies") == 15


def test_delete_all_leaves_no_personal_text_in_the_database_files(client, richard_env):
    seed(client)
    result = client.post("/api/v1/delete", json={"scope": "all", "confirm": "DELETE"})
    assert result.status_code == 200 and result.json()["affected"]["settings"] >= 1
    assert client.get("/api/v1/settings").json()["display_name"] == "Prakash"
    assert count(client, "/activities") == 0 and count(client, "/notes") == 0
    for name in ("owner.db", "owner.db-wal"):
        path = richard_env / name
        if path.exists():
            content = path.read_bytes()
            assert b"A post about speculative" not in content, name
            assert b"Read about quantisation" not in content, name


def test_an_export_never_crosses_workspaces(client):
    seed(client)
    sample = client.get("/api/v1/export", headers={"X-Richard-Workspace": "sample"}).json()
    assert sample["workspace"] == "sample"
    assert all(row["title"].startswith("[Sample]") for row in sample["tables"]["developments"])
    with db.connect("owner") as conn:
        assert conn.execute("SELECT count(*) FROM items WHERE source_id LIKE 'sample-%'").fetchone()[0] == 0


@pytest.mark.parametrize(
    "rows",
    [{"settings": [{"key": "a", "value_json": "1", "extra": 1}]}, {"sqlite_master": []}, {"settings": [1]}],
)
def test_a_hand_made_archive_is_refused_without_changes(client, rows):
    from server.intel import datacontrol

    seed(client)
    with db.connect("owner") as conn:
        document = datacontrol.export(conn)
        document["tables"] = rows
        real_export = datacontrol.export
        datacontrol.export = lambda _conn: document
        try:
            archive = datacontrol.encrypt(conn, PASSPHRASE)
        finally:
            datacontrol.export = real_export
    body = {"archive": archive, "passphrase": PASSPHRASE, "confirm": "RESTORE"}
    assert client.post("/api/v1/restore", json=body).status_code == 422
    assert count(client, "/intel/developments") == 1


def test_import_staging_never_travels_in_a_backup(client, conn):
    pasted = "You said:\nmy unconfirmed words\nChatGPT said:\nan answer"
    assert client.post("/api/v1/imports/preview", json={"text": pasted}).status_code == 200
    document = client.get("/api/v1/export")
    assert not any(name.startswith("import_") for name in document.json()["tables"])
    assert "my unconfirmed words" not in document.text
    archive = client.post("/api/v1/export", json={"passphrase": PASSPHRASE}).json()
    body = {"archive": archive, "passphrase": PASSPHRASE, "confirm": "RESTORE"}
    assert client.post("/api/v1/restore", json=body).status_code == 200
    assert conn.execute("SELECT count(*) FROM import_previews").fetchone()[0] == 0
