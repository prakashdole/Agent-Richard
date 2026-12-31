"""Full export uploads: formats, limits, the index, batch previews and clean-up."""

import io
import json
import os
import stat
import tracemalloc
import zipfile

import pytest
from fastapi.testclient import TestClient

from server import jobs
from server.app import create_app
from server.personal import exports, parsers, uploads

API = "/api/v1"
ANSWER = "The KV cache keeps the keys and values of earlier tokens."


def chatgpt(cid, title, question, answer=ANSWER, at=1_798_000_000):
    def node(parent, children, role=None, text="", **metadata):
        message = None
        if role:
            content = {"content_type": "text", "parts": [text]}
            message = {"author": {"role": role}, "content": content, "metadata": metadata}
        return {"parent": parent, "children": children, "message": message}

    return {
        "title": title,
        "create_time": at,
        "update_time": at + 60,
        "conversation_id": cid,
        "current_node": "a",
        "mapping": {
            "r": node(None, ["u"]),
            "u": node("r", ["a"], "user", question),
            "a": node("u", [], "assistant", answer, model_slug="gpt-5"),
        },
    }


THREE = [
    chatgpt("c1", "Cache", "How does the KV cache grow?", at=1_796_000_000),
    chatgpt("c2", "Drafting", "How does speculative decoding work?", at=1_797_000_000),
    chatgpt("c3", "Kernels", "How do CUDA kernels run?", at=1_798_000_000),
]


def zipped(files: dict, compression=zipfile.ZIP_DEFLATED) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression) as archive:
        for name, body in files.items():
            archive.writestr(name, body if isinstance(body, str | bytes) else json.dumps(body))
    return out.getvalue()


def call(client, method, path, status=200, **kwargs):
    response = client.request(method, API + path, **kwargs)
    assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text}"
    return response.json()


def upload(client, body, name="export.zip", status=200):
    data = json.dumps(body).encode() if isinstance(body, list | dict) else body
    headers = {"content-type": "application/octet-stream"}
    return call(
        client, "POST", "/imports/upload", status, params={"name": name}, content=data, headers=headers
    )


def files(data_dir):
    folder = data_dir / "imports"
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def batch(client, index, **body):
    return call(client, "POST", f"/imports/index/{index['index_id']}/preview", json=body)


def confirm(client, shown, skip=()):
    choices = [{"temp_id": c["temp_id"], "include": c["key"] not in skip} for c in shown["conversations"]]
    body = {"preview_id": shown["preview_id"], "conversations": choices}
    return call(client, "POST", "/imports/confirm", json=body)


def titles(shown):
    return [c["title"] for c in shown["conversations"]]


# --- formats ------------------------------------------------------------------------------


def test_zip_with_conversations_json(client, conn, richard_env):
    index = upload(client, zipped({"conversations.json": THREE, "chat.html": "<html/>", "user.json": {}}))
    assert (index["origin"], index["file_name"]) == ("chatgpt", "export.zip")
    assert (index["total"], index["new"], index["duplicates"], index["revisions"]) == (3, 3, 0, 0)
    assert titles(index) == ["Kernels", "Drafting", "Cache"]  # newest first
    first = index["conversations"][0]
    assert (first["turn_count"], first["model"], first["state"]) == (2, "gpt-5", "pending")
    assert first["updated_at"] > first["started_at"] and first["duplicate"]["status"] == "new"
    assert index["expires_at"] == "2026-12-31T07:00:00Z"
    (name,) = files(richard_env)
    folder = richard_env / "imports"
    assert stat.S_IMODE((folder / name).stat().st_mode) == 0o600
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    conn.commit()
    stored = [
        str(v)
        for table in ("import_uploads", "import_upload_items", "import_previews")
        for row in conn.execute(f"SELECT * FROM {table}")
        for v in row
    ]
    assert stored and not any("KV cache grow" in v or "earlier tokens" in v for v in stored)


def test_bare_claude_array_and_untitled_conversations(client):
    def claude(uuid, name, text):
        message = {"uuid": "m" + uuid, "parent_message_uuid": parsers.CLAUDE_ROOT, "sender": "human"}
        message["content"] = [{"type": "text", "text": text}]
        return {"uuid": uuid, "name": name, "created_at": "2026-12-01T10:00:00Z", "chat_messages": [message]}

    index = upload(client, [claude("1", "", "My private question"), claude("2", "Plan", "Two")], "c.json")
    assert index["origin"] == "claude"
    # A title cut from a message would be message text, so an untitled one stays untitled.
    assert sorted(titles(index)) == ["Plan", "Untitled conversation"]


def test_numbered_shards_of_newer_exports(client):
    body = zipped({"conversations-000.json": THREE[:2], "conversations-001.json": THREE[2:]})
    index = upload(client, body)
    assert index["total"] == 3
    assert [
        t["text"] for c in batch(client, index)["conversations"] for t in c["turns"] if t["idx"] == 0
    ] == [
        "How does the KV cache grow?",
        "How does speculative decoding work?",
        "How do CUDA kernels run?",
    ]


def activity(prompt, time, reply="<p>Yes.</p>"):
    return {
        "header": "Gemini Apps",
        "title": f"Prompted {prompt}",
        "time": time,
        "safeHtmlItem": [{"html": reply}],
    }


def test_gemini_takeout_zip_groups_by_day(client):
    records = [
        activity("third", "2026-12-30T19:00:00Z"),  # already 31 Dec in Kolkata
        activity("second", "2026-12-30T11:00:00Z"),
        {"header": "Gemini Apps", "title": "Used Gemini Apps", "time": "2026-12-30T10:30:00Z"},
        activity("first", "2026-12-30T10:00:00Z"),
    ]
    body = zipped(
        {
            "Takeout/My Activity/Gemini Apps/MyActivity.json": records,
            "Takeout/My Activity/Search/MyActivity.json": [activity("not gemini", "2026-12-30T10:00:00Z")],
        }
    )
    index = upload(client, body, "takeout.zip")
    assert index["origin"] == "gemini" and index["total"] == 2
    assert titles(index) == ["Gemini activity · 2026-12-31", "Gemini activity · 2026-12-30"]
    assert any("grouped by day" in w for w in index["warnings"])
    shown = batch(client, index)
    assert [[t["text"] for t in c["turns"]] for c in shown["conversations"]] == [
        ["first", "Yes.", "second", "Yes."],
        ["third", "Yes."],
    ]
    assert len(confirm(client, shown)["created"]) == 2


def card(prompt, when):
    return (
        '<div class="outer-cell mdl-cell"><div class="mdl-grid">'
        '<div class="header-cell"><p class="mdl-typography--title">Gemini Apps</p></div>'
        f'<div class="content-cell mdl-typography--body-1">Prompted&nbsp;{prompt}<br>{when}<br><p>Ok.</p></div>'
        '<div class="content-cell mdl-typography--body-1 mdl-typography--text-right"></div></div></div>'
    )


def test_gemini_html_activity(client, monkeypatch):
    monkeypatch.setattr(exports, "CHUNK", 64)  # cards span many reads
    cards = card("What is HBM?", "Dec 30, 2026, 10:15:00 PM IST") + card(
        "And GDDR?", "Dec 30, 2026, 9:15:00 PM IST"
    )
    page = f"<!DOCTYPE html><html><head><style>x{{}}</style></head><body>{cards}</body></html>"
    index = upload(client, zipped({"Takeout/My Activity/Gemini Apps/My Activity.html": page}))
    assert index["total"] == 1 and index["conversations"][0]["turn_count"] == 4
    (shown,) = batch(client, index)["conversations"]
    assert [t["text"] for t in shown["turns"]] == ["And GDDR?", "Ok.", "What is HBM?", "Ok."]


# --- limits and damage ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b'{"mapping": {}}', "not a list"),
        (b'{"data_files": [], "version": "1.0"}', "manifest"),
        (b"just words", "not a list"),
        (b'[{"a": 1}, ', "damaged or incomplete"),
        (b"[1, 2, 3]", "No conversations"),
        (b"[]", "No conversations"),
        (b"PK\x03\x04 this is not a zip", "damaged"),
        (zipped({"inner.zip": b"PK\x03\x04"}), "holds another .zip"),
        (zipped({"notes.txt": "x"}), "No conversations.json"),
    ],
)
def test_unusable_files_are_refused_and_deleted(client, richard_env, body, message):
    assert message in upload(client, body, status=422)["message"]
    assert files(richard_env) == []


def test_corrupt_member_data_is_refused(client, richard_env):
    body = bytearray(zipped({"conversations.json": THREE}, zipfile.ZIP_STORED))
    at = body.index(b"Cache")
    body[at] = ord("X")  # the stored bytes no longer match their checksum
    assert "damaged" in upload(client, bytes(body), status=422)["message"]
    assert files(richard_env) == []


def test_member_over_the_size_limit(client, richard_env, monkeypatch):
    monkeypatch.setattr(exports, "MAX_MEMBER", 200)
    assert "over 512 MiB" in upload(client, zipped({"conversations.json": THREE}), status=422)["message"]
    assert "over 512 MiB" in upload(client, THREE, "c.json", status=422)["message"]  # stops reading too
    assert files(richard_env) == []


def test_upload_cap_is_checked_before_and_while_streaming(client, richard_env, monkeypatch):
    monkeypatch.setattr(exports, "MAX_UPLOAD", 100)
    assert upload(client, b"[" + b" " * 200 + b"]", status=413)["code"] == "too_large"
    chunks = iter([b"[" + b" " * 80, b" " * 80 + b"]"])  # chunked: no Content-Length
    response = client.post(f"{API}/imports/upload", params={"name": "a.json"}, content=chunks)
    assert response.status_code == 413
    assert upload(client, b"", status=422)["message"] == "The file is empty."
    assert files(richard_env) == []


def test_one_huge_conversation_is_skipped_and_the_rest_kept(client, monkeypatch):
    monkeypatch.setattr(exports, "CHUNK", 128)
    monkeypatch.setattr(exports, "MAX_ELEMENT", 2000)
    # Braces, quotes and backslashes inside strings must not confuse the skip.
    huge = chatgpt("big", "Big", 'a "}" ] \\ { é ' * 600)
    index = upload(client, [THREE[0], huge, THREE[1]], "conversations.json")
    assert sorted(titles(index)) == ["Cache", "Drafting"]
    assert index["warnings"] == ["Conversation number 2 is over 50 MiB and was skipped."]
    assert [c["turns"][0]["text"] for c in batch(client, index)["conversations"]] == [
        "How does the KV cache grow?",
        "How does speculative decoding work?",
    ]


def test_array_offsets_survive_small_reads_and_odd_bytes(monkeypatch):
    monkeypatch.setattr(exports, "CHUNK", 5)
    values = [{"t": "héllo ✓ 𝔘"}, {"t": 'a,]}\\"b'}, 12345, "x" * 40]
    data = b"\xef\xbb\xbf [ " + " ,\n".join(json.dumps(v, ensure_ascii=False) for v in values).encode() + b"]"
    found = list(exports.iter_array(io.BytesIO(data)))
    assert [v for _, _, v in found] == values
    assert [json.loads(data[start : start + length]) for start, length, _ in found] == values
    broken = b'[{"t": 1}, {"t" 2}, ' + b'{"t": 3}, ' * 100 + b"{}]"
    reader = exports.iter_array(io.BytesIO(broken))
    assert next(reader)[2] == {"t": 1}
    with pytest.raises(exports.ExportError):
        next(reader)


def test_unpaired_surrogates_do_not_break_storage(client):
    body = json.dumps([chatgpt("s", "Odd \ud800", "why \udfff now")]).encode()
    index = upload(client, body, "c.json")
    assert confirm(client, batch(client, index))["created"]


def test_memory_stays_bounded_on_a_large_export(conn, tmp_path):
    filler = "speculative decoding keeps a small drafter next to the target model. " * 800
    path = tmp_path / "conversations.json"
    with path.open("w") as out:
        out.write("[")
        for number in range(560):
            out.write("," if number else "")
            json.dump(chatgpt(f"c{number}", f"Talk {number}", filler, filler), out)
        out.write("]")
    assert path.stat().st_size > 60_000_000
    uploads.scan(conn, path.parent / "conversations.json")  # warm caches outside the measurement
    tracemalloc.start()
    try:
        items, _ = uploads.scan(conn, path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(items) == 560
    assert peak < 16 * 1024 * 1024, f"peak {peak / 1048576:.1f} MiB"


# --- duplicates, batches and clean-up -----------------------------------------------------------


def import_first(client, conversation):
    index = upload(client, [conversation], "one.json")
    return confirm(client, batch(client, index))["created"][0]


def test_duplicates_and_revisions_against_saved_conversations(client, richard_env):
    saved = import_first(client, THREE[0])
    assert files(richard_env) == []  # everything in that upload was confirmed
    longer = chatgpt("c2", "Drafting", "How does speculative decoding work?", "A longer answer.")
    import_first(client, THREE[1])
    index = upload(client, [THREE[0], longer, THREE[2], THREE[2]], "conversations.json")
    assert (index["new"], index["duplicates"], index["revisions"]) == (1, 2, 1)
    listed = call(client, "GET", f"/imports/index/{index['index_id']}", params={"status": "duplicate"})
    assert listed["matched"] == 2
    assert saved in [c["duplicate"]["existing_id"] for c in listed["conversations"]]
    shown = batch(client, index)
    assert (shown["matched"], shown["remaining"], shown["skipped_duplicates"]) == (2, 0, 2)
    assert [c["duplicate"]["status"] for c in shown["conversations"]] == ["revision", "new"]
    assert confirm(client, shown)["revisions"]
    assert files(richard_env) == []


def test_batches_of_fifty_until_the_file_is_gone(client, richard_env):
    many = [
        chatgpt(f"m{n}", f"Talk {n:02d}", f"Question number {n} about CUDA?", at=1_790_000_000 + n * 3600)
        for n in range(53)
    ]
    index = upload(client, many, "conversations.json")
    assert index["total"] == 53 and len(index["conversations"]) == 50 and index["next_cursor"] == "o50"
    path = f"/imports/index/{index['index_id']}"
    rest = call(client, "GET", path, params={"cursor": index["next_cursor"]})
    assert len(rest["conversations"]) == 3 and rest["next_cursor"] is None
    assert call(client, "GET", path, params={"q": "talk 07"})["matched"] == 1
    shown = batch(client, index)
    assert (shown["matched"], shown["remaining"], len(shown["conversations"])) == (53, 3, 50)
    assert shown["conversations"][0]["title"] == "Talk 00" and not shown["index_closed"]  # oldest first
    skipped = shown["conversations"][0]["key"]
    assert len(confirm(client, shown, skip={skipped})["created"]) == 49
    states = {c["key"]: c["state"] for c in call(client, "GET", path, params={"limit": 200})["conversations"]}
    assert states[skipped] == "skipped" and list(states.values()).count("imported") == 49
    assert files(richard_env)
    last = batch(client, index)
    assert (last["matched"], last["remaining"]) == (3, 0)
    confirm(client, last)
    assert files(richard_env) == []
    call(client, "GET", path, 404)


def test_batch_by_keys_and_dates(client):
    index = upload(client, THREE, "conversations.json")
    keys = {c["title"]: c["key"] for c in index["conversations"]}
    assert titles(batch(client, index, keys=[keys["Kernels"], keys["Cache"]])) == ["Cache", "Kernels"]
    day = index["conversations"][1]["started_at"][:10]
    assert titles(batch(client, index, **{"from": day, "to": day})) == ["Drafting"]
    assert batch(client, index, keys=["nope"])["conversations"] == []
    call(client, "POST", "/imports/index/idx_missing/preview", 404, json={})


def test_cancel_removes_the_file_and_its_previews(client, conn, richard_env):
    index = upload(client, THREE, "conversations.json")
    shown = batch(client, index)
    path = f"/imports/index/{index['index_id']}/cancel"
    assert call(client, "POST", path)["cancelled"] is True
    assert files(richard_env) == []
    body = {"preview_id": shown["preview_id"], "conversations": []}
    call(client, "POST", "/imports/confirm", 404, json=body)
    assert call(client, "POST", path)["cancelled"] is False


def test_cancelling_a_batch_preview_keeps_the_upload(client, richard_env):
    index = upload(client, THREE, "conversations.json")
    call(client, "POST", "/imports/cancel", json={"preview_id": batch(client, index)["preview_id"]})
    assert batch(client, index)["matched"] == 3 and files(richard_env)


def test_expiry_is_thirty_minutes_after_the_last_use(client, conn, richard_env, monkeypatch):
    index = upload(client, THREE, "conversations.json")
    path = f"/imports/index/{index['index_id']}"
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T06:50:00Z")
    assert call(client, "GET", path)["expires_at"] == "2026-12-31T07:20:00Z"
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T07:10:00Z")
    jobs.run_pending()  # the first timer finds it in use and sets another
    assert files(richard_env)
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T07:21:00Z")
    jobs.run_pending()
    assert files(richard_env) == []
    conn.commit()
    assert conn.execute("SELECT count(*) FROM import_upload_items").fetchone()[0] == 0
    call(client, "GET", path, 404)


def test_an_expired_upload_goes_on_the_next_personal_request(client, richard_env, monkeypatch):
    upload(client, THREE, "conversations.json")
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T07:00:01Z")
    call(client, "GET", "/conversations")
    assert files(richard_env) == []


def test_startup_removes_files_nothing_is_using(client, richard_env, monkeypatch):
    upload(client, THREE, "conversations.json")
    orphan = richard_env / "imports" / "idx_orphan.upload"
    orphan.write_text("[]")
    os.utime(orphan, (1, 1))
    monkeypatch.setenv("RICHARD_FAKE_NOW", "2026-12-31T08:00:00Z")
    with TestClient(create_app(), base_url="http://127.0.0.1:8787", headers={"X-Richard": "1"}):
        assert files(richard_env) == []


def test_deleting_personal_data_deletes_uploads(client, richard_env):
    upload(client, THREE, "conversations.json")
    removed = call(client, "POST", "/delete", json={"scope": "conversations", "confirm": "DELETE"})
    assert removed["affected"]["import_uploads"] == 1 and files(richard_env) == []


def test_a_deleted_conversation_can_be_imported_from_the_same_upload(client):
    saved = import_first(client, THREE[0])
    index = upload(client, THREE, "conversations.json")
    call(client, "DELETE", f"/conversations/{saved}")
    shown = batch(client, index)
    assert shown["skipped_duplicates"] == 0 and titles(shown) == ["Cache", "Drafting", "Kernels"]
