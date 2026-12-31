import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from server.personal import parsers

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "personal"
TZ = ZoneInfo("Asia/Kolkata")


def one(text=None, files=(), **kwargs):
    conversations, _ = parsers.parse(text, list(files), tz=TZ, **kwargs)
    assert len(conversations) == 1
    return conversations[0]


def roles(conversation):
    return [t["role"] for t in conversation.turns]


def test_sample_fixture():
    conversation = one((FIXTURES / "sample_chat.txt").read_text())
    assert conversation.origin == "chatgpt"
    assert conversation.title == "vLLM setup on the H100"
    assert roles(conversation) == ["user", "assistant"] * 4 + ["user"]
    assert not conversation.needs_role_review
    assert "async def one" in conversation.turns[5]["text"]


@pytest.mark.parametrize(
    ("text", "origin"),
    [
        ("You said:\nhi there\nClaude responded:\nHello.", "claude"),
        ("You said\nhi there\nGemini said\nHello.", "gemini"),
        ("User: hi there\nAssistant: Hello.", "unknown"),
        ("Me: hi there\nChatGPT: Hello.", "chatgpt"),
        ("Human: hi there\n\nAI: Hello.", "unknown"),
        ("## User\nhi there\n## Assistant\nHello.", "unknown"),
        ("**User:** hi there\n**Assistant:** Hello.", "unknown"),
        ("**You**:\nhi there\n**Claude**:\nHello.", "claude"),
    ],
)
def test_role_markers(text, origin):
    conversation = one(text)
    assert roles(conversation) == ["user", "assistant"]
    assert conversation.turns[0]["text"] == "hi there"
    assert conversation.turns[1]["text"] == "Hello."
    assert conversation.origin == origin


def test_text_without_markers_is_never_guessed():
    conversation = one("What is a KV cache? It stores keys and values.")
    assert roles(conversation) == ["unknown"]
    assert conversation.needs_role_review and conversation.origin == "unknown"
    _, warnings = parsers.parse("plain words only", [], tz=TZ)
    assert any("speaker" in w for w in warnings)


def test_markers_inside_code_and_prose_are_text():
    text = (
        "Me: show a config\nChatGPT: Here:\n```yaml\nUser: admin\nAssistant: none\n```\n"
        "**Claude:** is another option.\nYou said this earlier too."
    )
    conversation = one(text)
    assert roles(conversation) == ["user", "assistant"]
    assert "User: admin" in conversation.turns[1]["text"]
    assert "**Claude:** is another option." in conversation.turns[1]["text"]


def test_long_preamble_is_unknown_not_dropped():
    text = "\n".join(f"line {i}" for i in range(6)) + "\nYou said:\nhi\nChatGPT said:\nhello"
    conversation = one(text)
    assert roles(conversation) == ["unknown", "user", "assistant"]
    assert conversation.needs_role_review


def test_several_conversations_in_one_paste():
    first = "Alpha\nYou said:\none\nChatGPT said:\ntwo\n"
    for separator in ("=====\n", "--- new conversation ---\n"):
        found, _ = parsers.parse(first + separator + "You said:\nthree\nChatGPT said:\nfour", [], tz=TZ)
        assert [c.turns[0]["text"] for c in found] == ["one", "three"]
    found, _ = parsers.parse(first + "# Beta\n\nYou said:\nthree\nChatGPT said:\nfour", [], tz=TZ)
    assert [c.title for c in found] == ["Alpha", "Beta"]


def test_horizontal_rules_and_headings_in_answers_do_not_split():
    text = "You said:\nq\nChatGPT said:\nfirst\n---\n# Heading in the answer\nmore\n"
    assert "Heading in the answer" in one(text).turns[1]["text"]


def chatgpt_export():
    def node(node_id, parent, children, role=None, text="", **message):
        body = None
        if role:
            body = {
                "author": {"role": role},
                "content": {"content_type": "text", "parts": [text]},
                "metadata": {},
                **message,
            }
        return {"id": node_id, "parent": parent, "children": children, "message": body}

    mapping = {
        "root": node("root", None, ["sys"]),
        "sys": node("sys", "root", ["u1"], "system", "secret system prompt"),
        "u1": node("u1", "sys", ["a1", "a2"], "user", "What is TTFT?"),
        "a1": node("a1", "u1", [], "assistant", "old regenerated answer"),
        "a2": node("a2", "u1", ["tool"], "assistant", "Time to first token."),
        "tool": node("tool", "a2", ["a3"], "tool", "search output"),
        "a3": node("a3", "tool", [], "assistant", "It includes prefill."),
    }
    mapping["a2"]["message"]["metadata"] = {"model_slug": "gpt-5"}
    return [
        {
            "title": "TTFT",
            "create_time": 1798000000.5,
            "conversation_id": "c-1",
            "current_node": "a3",
            "mapping": mapping,
        }
    ]


def test_chatgpt_export_follows_current_branch():
    conversation = one(files=[("conversations.json", json.dumps(chatgpt_export()))])
    assert conversation.origin == "chatgpt" and conversation.model == "gpt-5"
    assert conversation.external_id == "c-1" and conversation.started_at.endswith("Z")
    assert [t["text"] for t in conversation.turns] == [
        "What is TTFT?",
        "Time to first token.\n\nIt includes prefill.",
    ]
    assert "regenerated" not in json.dumps(conversation.turns)


def test_chatgpt_export_without_current_node_takes_deepest_leaf():
    data = chatgpt_export()
    del data[0]["current_node"]
    assert "It includes prefill." in one(files=[("c.json", json.dumps(data))]).turns[1]["text"]


def test_claude_export_takes_latest_branch_and_content_blocks():
    root = parsers.CLAUDE_ROOT

    def message(uuid, parent, sender, text, at, content=None):
        return {
            "uuid": uuid,
            "parent_message_uuid": parent,
            "sender": sender,
            "text": text,
            "content": content if content is not None else [{"type": "text", "text": text}],
            "created_at": f"2026-12-01T10:00:{at:02d}Z",
        }

    blocks = [{"type": "thinking", "thinking": "private"}, {"type": "text", "text": "New answer."}]
    data = [
        {
            "uuid": "cl-1",
            "name": "Branches",
            "created_at": "2026-12-01T10:00:00Z",
            "chat_messages": [
                message("m1", root, "human", "Question", 1),
                message("m2", "m1", "assistant", "Old answer.", 2),
                message("m3", "m1", "assistant", "", 3, blocks),
            ],
        }
    ]
    conversation = one(files=[("conversations.json", json.dumps(data))])
    assert conversation.origin == "claude" and conversation.external_id == "cl-1"
    assert [t["text"] for t in conversation.turns] == ["Question", "New answer."]


def activity(title, time, reply=None, **extra):
    record = {"header": "Gemini Apps", "title": title, "time": time, "products": ["Gemini Apps"], **extra}
    if reply:
        record["safeHtmlItem"] = [{"html": reply}]
    return record


def test_gemini_takeout_json_groups_by_local_day():
    data = [
        activity("Prompted second", "2026-12-30T19:00:00.000Z"),  # 31 Dec 00:30 in Kolkata
        activity("Prompted first", "2026-12-30T10:00:00.000Z", "<p>An <b>answer</b></p>"),
        activity("Used Gemini Apps", "2026-12-30T10:00:01.000Z"),
    ]
    found, warnings = parsers.parse(None, [("MyActivity.json", json.dumps(data))], tz=TZ)
    assert [c.external_id for c in found] == ["day:2026-12-30", "day:2026-12-31"]
    assert [t["text"] for t in found[0].turns] == ["first", "An answer"]
    assert found[1].turns[1]["text"].startswith("[no reply")
    assert any("grouped by day" in w for w in warnings)


def test_gemini_takeout_html():
    html = """<!DOCTYPE html><html><body><div class="outer-cell">
    <div class="header-cell"><p class="mdl-typography--title">Gemini Apps</p></div>
    <div class="content-cell mdl-cell mdl-typography--body-1">Prompted&nbsp;What is HBM?<br>Dec 30, 2026, 10:15:00 PM IST<br><p>High bandwidth memory.</p></div>
    <div class="content-cell mdl-typography--body-1 mdl-typography--text-right"></div>
    <div class="content-cell mdl-typography--caption"><b>Products:</b><br>Gemini Apps</div></div></body></html>"""
    conversation = one(files=[("My Activity.html", html)])
    assert [t["text"] for t in conversation.turns] == ["What is HBM?", "High bandwidth memory."]
    assert conversation.started_at == "2026-12-30T16:45:00Z"


def test_generic_messages_json_and_markdown_file():
    data = {"title": "T", "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]}
    assert roles(one(files=[("a.json", json.dumps(data))])) == ["user"]
    bare = [{"role": "user", "content": "q"}, {"role": "assistant", "content": [{"text": "a"}]}]
    assert roles(one(files=[("b.json", json.dumps(bare))])) == ["user", "assistant"]
    assert roles(one(files=[("c.md", "## User\nq\n## Assistant\na")])) == ["user", "assistant"]


def test_owner_choice_of_origin_and_model_wins():
    conversation = one("Me: q\nAI: a", origin="gemini", model="gemini-3")
    assert (conversation.origin, conversation.model) == ("gemini", "gemini-3")


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("broken.json", '[{"mapping": '),
        ("other.json", '{"foo": 1}'),
        ("shape.json", '[{"mapping": {"a": 5}, "current_node": "a"}]'),
        ("list.json", "[1, 2, 3]"),
        ("page.html", "<html><body>nothing</body></html>"),
        ("manifest.json", '{"data_files": []}'),
    ],
)
def test_malformed_input_gives_a_safe_error(name, body):
    with pytest.raises(parsers.ParseError) as error:
        parsers.parse(None, [(name, body)], tz=TZ)
    assert str(error.value)


def test_one_bad_file_does_not_lose_the_others():
    found, warnings = parsers.parse(None, [("bad.json", "{"), ("ok.md", "Me: q\nAI: a")], tz=TZ)
    assert len(found) == 1 and any(w.startswith("bad.json") for w in warnings)


def test_limits():
    with pytest.raises(parsers.ParseError, match="5 MiB"):
        parsers.parse("a" * (parsers.MAX_BYTES + 1), [], tz=TZ)
    many = {"messages": [{"role": "user" if i % 2 else "assistant", "content": "x"} for i in range(20_002)]}
    with pytest.raises(parsers.ParseError, match="20,000"):
        parsers.parse(None, [("m.json", json.dumps(many))], tz=TZ)
    with pytest.raises(parsers.ParseError):
        parsers.parse("   ", [], tz=TZ)
