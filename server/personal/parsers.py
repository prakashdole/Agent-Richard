"""Turn exports and pasted chats into conversations with role-labelled turns.

Formats and their sources are documented in docs/analysis-rules.md. Nothing here
guesses a speaker: text without a marker becomes one `unknown` turn for review.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

MAX_BYTES = 5 * 1024 * 1024
MAX_TURNS = 20_000
CLAUDE_ROOT = "00000000-0000-4000-8000-000000000000"


class ParseError(ValueError):
    """Safe to show to the owner."""


@dataclass
class Conversation:
    origin: str
    title: str
    turns: list[dict] = field(default_factory=list)
    model: str | None = None
    external_id: str | None = None
    started_at: str | None = None
    needs_role_review: bool = False
    key: str | None = None  # its place in an uploaded export


def _iso(value) -> str | None:
    try:
        if isinstance(value, bool) or value is None or value == "":
            return None
        if isinstance(value, int | float):
            moment = datetime.fromtimestamp(value, UTC)
        else:
            moment = datetime.fromisoformat(str(value).strip())
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
        return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError, OSError):
        return None


def iso_time(value) -> str | None:
    """An export's time (epoch seconds or ISO text) as UTC ISO, else None."""
    return _iso(value)


def _utf8(text: str) -> str:
    """JSON may carry unpaired surrogates, which cannot be stored."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _clean(text: str) -> str:
    text = _utf8(text).replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text).strip()


def _title(candidate, turns: list[dict]) -> str:
    text = " ".join(_utf8(str(candidate or "")).split())
    if not text:
        first = next((t["text"] for t in turns if t["role"] == "user"), turns[0]["text"] if turns else "")
        text = " ".join(first.split())
    if not text:
        return "Untitled conversation"
    return text if len(text) <= 120 else text[:117].rstrip() + "…"


def _turns(pairs: list[tuple[str, str]]) -> list[dict]:
    """Drop empty messages and merge consecutive messages from the same speaker."""
    merged: list[list[str]] = []
    for role, text in pairs:
        text = _clean(text)
        if not text:
            continue
        if merged and merged[-1][0] == role:
            merged[-1][1] += "\n\n" + text
        else:
            merged.append([role, text])
    return [{"idx": i, "role": role, "text": text} for i, (role, text) in enumerate(merged)]


def _role(value) -> str | None:
    """Speaker of a structured message. None means a system or tool message to skip."""
    name = str(value or "").strip().lower()
    if name in ("user", "human", "you", "me"):
        return "user"
    if name in ("assistant", "ai", "model", "bot", "chatgpt", "claude", "gemini"):
        return "assistant"
    if name in ("system", "tool", "function", "developer"):
        return None
    return "unknown"


# --- ChatGPT export: conversations.json ----------------------------------------


def _active_branch(mapping: dict, current) -> list[dict]:
    if current not in mapping:
        leaves = [k for k, node in mapping.items() if isinstance(node, dict) and not node.get("children")]

        def rank(key):
            depth, node, seen = 0, mapping[key], set()
            while isinstance(node, dict) and node.get("parent") in mapping and node["parent"] not in seen:
                seen.add(node["parent"])
                node = mapping[node["parent"]]
                depth += 1
            message = mapping[key].get("message") or {}
            return depth, message.get("create_time") or 0

        current = max(leaves, key=rank) if leaves else None
    chain, seen = [], set()
    while current in mapping and current not in seen:
        seen.add(current)
        node = mapping[current]
        if not isinstance(node, dict):
            break
        chain.append(node)
        current = node.get("parent")
    return chain[::-1]


def _chatgpt_text(message: dict) -> str:
    content = message.get("content") or {}
    kind = content.get("content_type", "text")
    if kind in ("text", "multimodal_text"):
        parts = content.get("parts") or []
        out = []
        for part in parts:
            if isinstance(part, str):
                out.append(part)
            elif isinstance(part, dict):
                if isinstance(part.get("text"), str):
                    out.append(part["text"])
                elif "image" in str(part.get("content_type", "")):
                    out.append("[image]")
        return "\n".join(out)
    if kind == "code" and isinstance(content.get("text"), str):
        return f"```\n{content['text']}\n```"
    return ""  # reasoning, tool output, browsing quotes, memory context


def _chatgpt(item: dict) -> Conversation | None:
    mapping = item.get("mapping")
    if not isinstance(mapping, dict):
        return None
    pairs: list[tuple[str, str]] = []
    model = item.get("default_model_slug")
    for node in _active_branch(mapping, item.get("current_node")):
        message = node.get("message")
        if not isinstance(message, dict):
            continue
        metadata = message.get("metadata") or {}
        role = _role((message.get("author") or {}).get("role"))
        if role is None or metadata.get("is_visually_hidden_from_conversation"):
            continue
        if role == "assistant" and message.get("recipient") not in (None, "all"):
            continue  # a call to a tool, not something said to the owner
        if role == "assistant" and isinstance(metadata.get("model_slug"), str):
            model = metadata["model_slug"]
        pairs.append((role, _chatgpt_text(message)))
    turns = _turns(pairs)
    if not turns:
        return None
    return Conversation(
        origin="chatgpt",
        title=_title(item.get("title"), turns),
        turns=turns,
        model=model if isinstance(model, str) and model != "auto" else None,
        external_id=str(item.get("conversation_id") or item.get("id") or "") or None,
        started_at=_iso(item.get("create_time")),
    )


# --- Claude export: conversations.json -----------------------------------------


def _claude_branch(messages: list[dict]) -> list[dict]:
    """Follow parent links back from the newest message; keep file order if links are incomplete."""
    by_id = {m.get("uuid"): m for m in messages if m.get("uuid")}
    linked = len(messages) > 1 and all(
        m.get("parent_message_uuid") == CLAUDE_ROOT or m.get("parent_message_uuid") in by_id for m in messages
    )
    if not linked:
        return messages
    node = max(enumerate(messages), key=lambda p: (_iso(p[1].get("created_at")) or "", p[0]))[1]
    path, seen = [], set()
    while node is not None and node.get("uuid") not in seen:
        seen.add(node.get("uuid"))
        path.append(node)
        node = by_id.get(node.get("parent_message_uuid"))
    return path[::-1]


def _claude_text(message: dict) -> str:
    out = []
    for block in message.get("content") or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            out.append(block["text"])
        elif block.get("type") == "tool_use" and block.get("name") == "artifacts":
            body = (block.get("input") or {}).get("content")
            if isinstance(body, str):
                out.append(f"```\n{body}\n```")
    text = "\n\n".join(t for t in out if t.strip()) or str(message.get("text") or "")
    names = []
    for key in ("attachments", "files"):
        for entry in message.get(key) or []:
            name = entry.get("file_name") if isinstance(entry, dict) else None
            if name and name not in names:
                names.append(str(name))
    return "\n".join([text, *[f"[attached: {n}]" for n in names]])


def _claude(item: dict) -> Conversation | None:
    messages = [m for m in item.get("chat_messages") or [] if isinstance(m, dict)]
    pairs = [(role, _claude_text(m)) for m in _claude_branch(messages) if (role := _role(m.get("sender")))]
    turns = _turns(pairs)
    if not turns:
        return None
    return Conversation(
        origin="claude",
        title=_title(item.get("name") or item.get("summary"), turns),
        turns=turns,
        model=item.get("model") if isinstance(item.get("model"), str) else None,
        external_id=str(item.get("uuid") or "") or None,
        started_at=_iso(item.get("created_at")),
    )


# --- generic JSON: {"messages": [{"role", "content"}]} ---------------------------


def _content_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
    return ""


def _generic(item: dict, origin: str | None) -> Conversation | None:
    messages = item.get("messages")
    if not isinstance(messages, list):
        return None
    pairs = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = _role(message.get("role") or message.get("sender") or message.get("author"))
        if role:
            pairs.append((role, _content_text(message.get("content", message.get("text")))))
    turns = _turns(pairs)
    if not turns:
        return None
    named = item.get("origin") if item.get("origin") in ("chatgpt", "claude", "gemini", "other") else None
    return Conversation(
        origin=origin or named or "unknown",
        title=_title(item.get("title"), turns),
        turns=turns,
        model=item.get("model") if isinstance(item.get("model"), str) else None,
        external_id=str(item.get("id") or "") or None,
        started_at=_iso(item.get("created_at") or item.get("create_time")),
        needs_role_review=any(t["role"] == "unknown" for t in turns),
    )


# --- Gemini: Google Takeout > My Activity > Gemini Apps --------------------------

_PROMPTED = re.compile(r"^(?:prompted|asked)[\s\xa0:]+", re.IGNORECASE)
_APP_ID = re.compile(r"/app/(?:c/)?([A-Za-z0-9_-]{6,})")
_BLOCKS = {"p", "div", "li", "br", "tr", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table"}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCKS and tag != "br":
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    return re.sub(r"\n\s*\n+", "\n\n", "".join(parser.parts).replace("\xa0", " ")).strip()


def is_activity(record) -> bool:
    if not isinstance(record, dict) or "title" not in record or "time" not in record:
        return False
    products = record.get("products") if isinstance(record.get("products"), list) else []
    return any(re.search(r"gemini|bard", str(n), re.IGNORECASE) for n in [record.get("header"), *products])


def gemini_group_key(entry: dict, tz: ZoneInfo) -> str:
    """Takeout has no threads: the app link when there is one, else the owner's local day."""
    if entry["app_id"]:
        return f"app:{entry['app_id']}"
    if entry["at"]:
        return "day:" + datetime.fromisoformat(entry["at"]).astimezone(tz).date().isoformat()
    return "undated"


def gemini_conversations(entries: list[dict], tz: ZoneInfo, origin_warnings: list[str]) -> list[Conversation]:
    """`entries` are {prompt, reply, at, app_id}. Takeout has no threads, so group by day."""
    groups: dict[str, list[dict]] = {}
    for entry in sorted(entries, key=lambda e: e["at"] or ""):
        groups.setdefault(gemini_group_key(entry, tz), []).append(entry)
    out = []
    for key, rows in groups.items():
        pairs = []
        for row in rows:
            pairs.append(("user", row["prompt"]))
            # A missing reply would otherwise merge two prompts into one message.
            pairs.append(("assistant", row["reply"] or "[no reply saved in the Takeout export]"))
        turns = _turns(pairs)
        if not turns:
            continue
        title = f"Gemini activity · {key[4:]}" if key.startswith("day:") else _title(None, turns)
        out.append(
            Conversation(
                origin="gemini",
                title=title,
                turns=turns,
                external_id=key if key != "undated" else None,
                started_at=rows[0]["at"],
            )
        )
    if any(k.startswith("day:") for k in groups):
        origin_warnings.append(
            "Google Takeout does not record Gemini threads, so prompts are grouped by day."
        )
    if any(not e["reply"] for e in entries):
        missing = sum(1 for e in entries if not e["reply"])
        origin_warnings.append(f"{missing} Gemini prompt(s) had no reply saved in the export.")
    return out


def activity_entry(record: dict) -> dict:
    """One Takeout activity record as {prompt, reply, at, app_id, prompted}."""
    replies = record.get("safeHtmlItem") if isinstance(record.get("safeHtmlItem"), list) else []
    link = _APP_ID.search(str(record.get("titleUrl") or ""))
    title = str(record.get("title") or "")
    return {
        "prompt": _PROMPTED.sub("", title),
        "reply": "\n\n".join(
            html_to_text(str(i.get("html") or "")) for i in replies if isinstance(i, dict)
        ).strip(),
        "at": _iso(record.get("time")),
        "app_id": link[1] if link else None,
        "prompted": bool(_PROMPTED.match(title)),
    }


def _gemini_json(records: list[dict], tz: ZoneInfo, warnings: list[str]) -> list[Conversation]:
    entries = [activity_entry(r) for r in records if is_activity(r)]
    prompted = [e for e in entries if e["prompted"]]
    if prompted:
        entries = prompted  # the rest are events such as "Used Gemini Apps"
    else:
        warnings.append("No 'Prompted' records found; each activity title is treated as your prompt.")
    return gemini_conversations(entries, tz, warnings)


_HTML_TIME = re.compile(
    r"^(?:(?P<mon1>[A-Z][a-z]{2,8}) (?P<day1>\d{1,2}), (?P<year1>\d{4})|"
    r"(?P<day2>\d{1,2}) (?P<mon2>[A-Z][a-z]{2,8}) (?P<year2>\d{4})),? "
    r"(?P<h>\d{1,2}):(?P<m>\d\d):(?P<s>\d\d)[\s ]*(?P<ap>[AP]\.?M\.?)?",
    re.IGNORECASE,
)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _html_time(match: re.Match, tz: ZoneInfo) -> str | None:
    month = (match["mon1"] or match["mon2"])[:3].lower()
    if month not in _MONTHS:
        return None
    hour = int(match["h"])
    if match["ap"]:
        hour = hour % 12 + (12 if match["ap"].lower().startswith("p") else 0)
    try:
        moment = datetime(
            int(match["year1"] or match["year2"]),
            _MONTHS.index(month) + 1,
            int(match["day1"] or match["day2"]),
            hour,
            int(match["m"]),
            int(match["s"]),
            tzinfo=tz,
        )
    except ValueError:
        return None
    return _iso(moment.isoformat())


class _ActivityCards(HTMLParser):
    """Collect the body cell of each card in "My Activity.html"."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[str] = []
        self.depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        classes = dict(attrs).get("class") or ""
        if self.depth:
            if tag == "div":
                self.depth += 1
            if tag in _BLOCKS:
                self.parts.append("\n")
        elif (
            tag == "div"
            and {"content-cell", "mdl-typography--body-1"} <= set(classes.split())
            and "mdl-typography--text-right" not in classes  # the empty right-hand cell
        ):
            self.depth, self.parts = 1, []

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "div":
            self.depth -= 1
            if not self.depth:
                self.cards.append("".join(self.parts))
                return
        if tag in _BLOCKS and tag != "br":
            self.parts.append("\n")

    def handle_data(self, data):
        if self.depth:
            self.parts.append(data)


def card_entries(html: str, tz: ZoneInfo) -> list[dict]:
    """The prompts found in "My Activity.html" markup (a whole file or one card)."""
    parser = _ActivityCards()
    parser.feed(html)
    parser.close()
    entries = []
    for card in parser.cards:
        lines = card.replace("\xa0", " ").split("\n")
        for at, line in enumerate(lines):
            stamp = _HTML_TIME.match(line.strip())
            if not stamp:
                continue
            head = "\n".join(lines[:at]).strip()
            if _PROMPTED.match(head):
                entries.append(
                    {
                        "prompt": _PROMPTED.sub("", head),
                        "reply": re.sub(r"\n\s*\n+", "\n\n", "\n".join(lines[at + 1 :])).strip(),
                        "at": _html_time(stamp, tz),
                        "app_id": None,
                        "prompted": True,
                    }
                )
            break
    return entries


def _gemini_html(text: str, tz: ZoneInfo, warnings: list[str]) -> list[Conversation]:
    entries = card_entries(text, tz)
    if not entries:
        raise ParseError(
            "No Gemini prompts found in this HTML. Use My Activity.html from Takeout > My Activity > "
            "Gemini Apps."
        )
    return gemini_conversations(entries, tz, warnings)


# --- JSON dispatch ------------------------------------------------------------


def from_record(item: dict, origin: str | None = None) -> Conversation | None:
    """One conversation object from a ChatGPT, Claude or generic export."""
    if "mapping" in item:
        return _chatgpt(item)
    if "chat_messages" in item:
        return _claude(item)
    return _generic(item, origin)


def parse_json(data, origin: str | None, tz: ZoneInfo, warnings: list[str]) -> list[Conversation]:
    if isinstance(data, dict):
        if isinstance(data.get("conversations"), list):
            data = data["conversations"]
        elif "mapping" in data or "chat_messages" in data or "messages" in data:
            data = [data]
        elif isinstance(data.get("data_files"), list):
            raise ParseError(
                "This is the export manifest. Unzip the conversations archive and choose conversations.json."
            )
    if not isinstance(data, list):
        raise ParseError("This JSON has no conversations Richard understands.")
    if any(is_activity(r) for r in data):
        return _gemini_json(data, tz, warnings)
    items = [i for i in data if isinstance(i, dict)]
    if items and all("role" in i and "content" in i for i in items):
        items = [{"messages": items}]
    out, skipped = [], 0
    for item in items:
        found = from_record(item, origin)
        if found:
            out.append(found)
        else:
            skipped += 1
    if skipped:
        warnings.append(f"{skipped} entries had no readable messages and were skipped.")
    if not out:
        raise ParseError("This JSON has no conversations Richard understands.")
    return out


# --- pasted text and Markdown -------------------------------------------------

_USER_NAMES = ("You said", "You", "User", "Me", "Human")
_MODEL_NAMES = {
    "ChatGPT said": "chatgpt",
    "Claude responded": "claude",
    "Claude said": "claude",
    "Gemini said": "gemini",
    "ChatGPT": "chatgpt",
    "Claude": "claude",
    "Gemini": "gemini",
    "Assistant": None,
    "AI": None,
}
_STRONG = ("You said", "ChatGPT said", "Claude responded", "Claude said", "Gemini said")
_NAMES = "|".join(sorted({*_USER_NAMES, *_MODEL_NAMES}, key=len, reverse=True))
_MARKER = re.compile(
    rf"^[ \t]{{0,3}}(?P<hash>#{{1,6}}[ \t]*)?(?P<bold>\*\*|__)?[ \t]*(?P<name>{_NAMES}|USER|ASSISTANT)"
    r"(?P<c1>[ \t]*:)?[ \t]*(?P<close>\*\*|__)?(?P<c2>[ \t]*:)?(?P<rest>.*)$"
)
_SEPARATOR = re.compile(
    r"^\s*(?:={5,}|[-=]{3,}\s*(?:new |next )?(?:conversation|chat)\b[^\n]{0,80})\s*$", re.IGNORECASE
)
_TITLE_LINE = re.compile(r"^\s*(?:#\s+(?P<h>\S.*)|Title:\s*(?P<t>\S.*)|(?P<g>Conversation with Gemini))\s*$")


def _marker(line: str) -> dict | None:
    match = _MARKER.match(line)
    if not match:
        return None
    name = {"USER": "User", "ASSISTANT": "Assistant"}.get(match["name"], match["name"])
    colon = bool(match["c1"] or match["c2"])
    rest = match["rest"].strip()
    style = "heading" if match["hash"] else "bold" if match["bold"] else "plain"
    if rest and not colon:
        return None  # "You said that…" or "Claude is good" is prose, not a marker
    if name not in _STRONG and not colon and style == "plain":
        return None
    if match["bold"] and not match["close"]:
        return None
    return {"name": name, "rest": rest, "style": "plain" if name in _STRONG else style}


def _split_conversations(lines: list[str]) -> list[list[str]]:
    """Explicit separator lines, or a new title directly before a fresh user message."""
    parts: list[list[str]] = [[]]
    fenced, answered = False, False
    for at, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced:
            if _SEPARATOR.match(line):
                parts.append([])
                answered = False
                continue
            if answered and _TITLE_LINE.match(line):
                following = next((x for x in lines[at + 1 : at + 6] if x.strip()), "")
                found = _marker(following)
                if found and found["name"] in _USER_NAMES:
                    parts.append([])
                    answered = False
            found = _marker(line)
            if found and found["name"] in _MODEL_NAMES:
                answered = True
        parts[-1].append(line)
    return [p for p in parts if any(x.strip() for x in p)]


def _accepted_names(markers: list[tuple[int, dict]]) -> set[tuple[str, str]]:
    """Which (name, style) pairs really mark speakers in this paste.

    A chat copied from a web app uses the "… said:" headings. Otherwise the first user
    marker sets the style, and only one assistant name in that style counts, so a
    "**Claude:**" bullet inside an answer is left as text.
    """
    strong = {(m["name"], m["style"]) for _, m in markers if m["name"] in _STRONG}
    if strong:
        return strong
    users = [(at, m) for at, m in markers if m["name"] in _USER_NAMES]
    if not users:
        return set()
    first_at, first = users[0]
    accepted = {(m["name"], m["style"]) for _, m in users if m["style"] == first["style"]}
    models = [m for at, m in markers if at > first_at and m["name"] in _MODEL_NAMES]
    same = next((m for m in models if m["style"] == first["style"]), None)
    if same:
        accepted.add((same["name"], same["style"]))
    return accepted


def _parse_segment(lines: list[str], origin: str | None) -> Conversation | None:
    markers, fenced = [], False
    for at, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and (found := _marker(line)):
            markers.append((at, found))
    accepted = _accepted_names(markers)
    markers = [(at, m) for at, m in markers if (m["name"], m["style"]) in accepted]
    text = _clean("\n".join(lines))
    if not text:
        return None
    if not markers:
        turns = [{"idx": 0, "role": "unknown", "text": text}]
        return Conversation(
            origin=origin or "unknown", title=_title(None, turns), turns=turns, needs_role_review=True
        )
    pairs: list[tuple[str, str]] = []
    preamble = _clean("\n".join(lines[: markers[0][0]]))
    title, review = None, False
    if preamble:
        kept = [x.strip() for x in preamble.split("\n") if x.strip()]
        if len(kept) <= 3 and len(preamble) <= 300:
            title = re.sub(r"^(#+\s*|Title:\s*)", "", kept[0]).strip("*_ ")
            if title == "Conversation with Gemini":
                title = None
        else:
            pairs.append(("unknown", preamble))
            review = True
    detected = None
    for number, (at, marker) in enumerate(markers):
        end = markers[number + 1][0] if number + 1 < len(markers) else len(lines)
        role = "user" if marker["name"] in _USER_NAMES else "assistant"
        detected = detected or _MODEL_NAMES.get(marker["name"])
        pairs.append((role, "\n".join([marker["rest"], *lines[at + 1 : end]])))
    turns = _turns(pairs)
    if not turns:
        return None
    return Conversation(
        origin=origin or detected or "unknown",
        title=_title(title, turns),
        turns=turns,
        needs_role_review=review,
    )


def parse_text(text: str, origin: str | None = None) -> list[Conversation]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("").split("\n")
    found = [_parse_segment(segment, origin) for segment in _split_conversations(lines)]
    return [c for c in found if c]


# --- entry point ---------------------------------------------------------------


def parse(
    text: str | None,
    files: list[tuple[str, str]],
    *,
    origin: str | None = None,
    model: str | None = None,
    tz: ZoneInfo | None = None,
) -> tuple[list[Conversation], list[str]]:
    """`files` are (name, decoded text). One bad file becomes a warning, not a lost batch."""
    tz = tz or ZoneInfo("Asia/Kolkata")
    inputs = ([("pasted text", text)] if text and text.strip() else []) + list(files)
    if not inputs:
        raise ParseError("Paste a conversation or choose a file.")
    if sum(len(body.encode("utf-8", "replace")) for _, body in inputs) > MAX_BYTES:
        raise ParseError("That is more than 5 MiB. Import it in smaller pieces.")
    out: list[Conversation] = []
    warnings: list[str] = []
    errors: list[str] = []
    for name, body in inputs:
        stripped = body.lstrip(" \t\r\n")
        lower = name.lower()
        try:
            if stripped[:1] in "[{" and stripped:
                try:
                    data = json.loads(stripped)
                except (ValueError, RecursionError):
                    if lower.endswith(".json"):
                        raise ParseError("The JSON is damaged or incomplete.") from None
                    found = parse_text(body, origin)
                else:
                    found = parse_json(data, origin, tz, warnings)
            elif lower.endswith((".html", ".htm")) or stripped[:15].lower().startswith(
                ("<!doctype", "<html")
            ):
                found = _gemini_html(body, tz, warnings)
            else:
                found = parse_text(body, origin)
            if not found:
                raise ParseError("No conversation text found.")
        except ParseError as error:
            errors.append(f"{name}: {error}")
            continue
        except (AttributeError, TypeError, KeyError, ValueError, RecursionError):
            errors.append(f"{name}: the file is not in a shape Richard understands.")
            continue
        out.extend(found)
    if not out:
        raise ParseError(" ".join(errors) or "No conversation text found.")
    if sum(len(c.turns) for c in out) > MAX_TURNS:
        raise ParseError("That is more than 20,000 messages. Import it in smaller pieces.")
    for conversation in out:
        conversation.model = model or conversation.model
        if origin:
            conversation.origin = origin
    if any(c.needs_role_review for c in out):
        warnings.append("Some text has no speaker labels. Set who said it before confirming.")
    return out, list(dict.fromkeys([*warnings, *errors]))
