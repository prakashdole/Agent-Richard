"""Group items into developments (SPEC §4 duplicate removal, related developments).

Strong signals (same URL, arXiv id, release tag, hub id, model name, repository) merge on
their own. Title similarity merges are marked "suggested" so they can be split or undone.
"""

import json
import re
import sqlite3
import unicodedata
from datetime import timedelta
from urllib.parse import urlsplit

from server import clock
from server.errors import ApiError
from server.ids import new_id
from server.intel import capability, classify
from server.intel.registry import HIGHLIGHT_ONLY
from server.intel.textutil import jaccard, title_tokens
from server.intel.urls import arxiv_id, publisher

# Which item speaks for a development: the author's own page beats coverage and posts.
AUTHORITY = {"announcement": 5, "paper": 6, "release": 6, "model": 5, "repo": 4, "manual": 3, "post": 1}
RESERVED_HF = {"blog", "papers", "spaces", "datasets", "api", "docs", "collections"}


def normal_model(name: str) -> str:
    name = name.split("/")[-1]
    name = re.sub(
        r"\((minimal|none|low|medium|high|xhigh|max|thinking)[^)]*\)", "", name, flags=re.IGNORECASE
    )
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def strong_keys(item: dict) -> list[str]:
    """Identity keys of an item. Two items sharing one describe the same development."""
    raw = item.get("raw") or {}
    url = item.get("canonical_url") or item["url"]
    keys = []
    identifier = arxiv_id(url) or (item["native_id"] if item["item_type"] == "paper" else None)
    if identifier and re.fullmatch(r"\d{4}\.\d{4,5}", identifier):
        keys.append(f"arxiv:{identifier}")
    parts = urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]
    if parts.path not in ("", "/") or parts.query:
        keys.append(f"url:{url}")
    if parts.hostname == "github.com" and len(segments) >= 2:
        repo = f"{segments[0]}/{segments[1]}".lower()
        if len(segments) >= 5 and segments[2:4] == ["releases", "tag"]:
            keys.append(f"rel:{repo}@{segments[4]}")
        elif len(segments) == 2:
            keys.append(f"gh:{repo}")
    if item["item_type"] == "release" and raw.get("repo") in HIGHLIGHT_ONLY and item.get("published_at"):
        # Some projects tag many builds a day; one day of them is one development.
        keys.append(f"relday:{raw['repo'].lower()}@{item['published_at'][:10]}")
    hub_id = None
    if parts.hostname == "huggingface.co" and len(segments) == 2 and segments[0] not in RESERVED_HF:
        hub_id = "/".join(segments)
    hub_id = raw.get("model_id") or raw.get("huggingface_id") or hub_id
    if hub_id:
        keys.append(f"hf:{hub_id.lower()}")
    if item["item_type"] == "model":
        name = normal_model(raw.get("model_name") or hub_id or item["title"])
        if len(name) >= 5:
            keys.append(f"model:{name}")
    return list(dict.fromkeys(keys))


# A named mathematical result: "the Poincaré conjecture", "conjecture of Birch and Swinnerton-Dyer".
_CAPITALISED = r"(?:[A-Z][\w'’-]*|abc)"
_NOUN = r"(?i:conjecture|theorem|hypothesis)\b"
_NAMED = re.compile(
    rf"((?:{_CAPITALISED} (?:and )?){{1,6}}){_NOUN}|"
    rf"\b{_NOUN} of ({_CAPITALISED}(?: (?:and )?{_CAPITALISED}){{0,3}})"
)
_ERDOS = re.compile(r"Erd[őo]s (?:problem )?#?(\d+)", re.IGNORECASE)
_NOT_A_NAME = frozenset(
    "a an the of on its our this another new open first full last rank major smooth famous long standing "  # noqa: SIM905
    "math "
    "mathematical millennium prize key ai openai anthropic google deepmind meta claude gpt gemini astra has "
    "proof proves proved disproves solves solved claims announces cracks refutes resolves settles says".split()
)
_LABS = {
    "openai": r"openai|chatgpt|\bgpt|codex|astra", "anthropic": r"anthropic|claude|opus|sonnet",
    "google": r"google|deepmind|gemini", "xai": r"\bxai\b|grok", "meta": r"\bmeta\b|llama",
    "deepseek": r"deepseek", "mistral": r"mistral", "qwen": r"qwen",
}  # fmt: skip


def result_names(title: str) -> set[str]:
    """Names of the mathematical results a title mentions; long names also as initials (BSD)."""
    names = {f"erdos {number}" for number in _ERDOS.findall(title)}
    for before, after in _NAMED.findall(title):
        plain = unicodedata.normalize("NFKD", before or after).encode("ascii", "ignore").decode().lower()
        words = re.split(r"[ -]+", re.sub(r"'s?\b", "", plain))
        words = [w for w in words if w.isalpha() and w != "and" and w not in _NOT_A_NAME]
        if words:
            names.add(" ".join(words))
        if len(words) >= 3:
            names.add("".join(w[0] for w in words))
    return names


def _labs(title: str) -> set[str]:
    return {lab for lab, pattern in _LABS.items() if re.search(pattern, title, re.IGNORECASE)}


def _claimed_result(title: str) -> set[str]:
    """Result names of a title that claims a solved or disproved result, else nothing."""
    names = result_names(title)
    return names if names and "math_solution" in capability.claims(title, None, item_type="post") else set()


class Index:
    """Recent developments by title, for similarity matching within one ingest run."""

    WINDOW = timedelta(days=4)
    # A named result is far more specific than shared words, and write-ups trail by about a week.
    RESULT_WINDOW = timedelta(days=10)

    def __init__(self, conn: sqlite3.Connection):
        self.entries: dict[str, tuple[frozenset[str], str, str]] = {}
        self.by_token: dict[str, set[str]] = {}
        self.results: dict[str, tuple[set[str], set[str], str]] = {}
        # Longer than the capability searches look back, so their older stories still find each other.
        since = clock.iso(clock.now() - timedelta(days=35))
        for row in conn.execute(
            "SELECT id, title, kind, event_at FROM developments WHERE status='active' AND event_at >= ?",
            (since,),
        ):
            self.add(row["id"], row["title"], row["kind"], row["event_at"])

    def add(self, dev_id: str, title: str, kind: str, event_at: str) -> None:
        tokens = title_tokens(title)
        self.entries[dev_id] = (tokens, kind, event_at)
        for token in tokens:
            self.by_token.setdefault(token, set()).add(dev_id)
        if kind not in ("paper", "repo") and (names := _claimed_result(title)):
            self.results[dev_id] = (names, _labs(title), event_at)

    def similar(self, title: str, event_at: str) -> str | None:
        return self._same_words(title, event_at) or self._same_result(title, event_at)

    def _same_result(self, title: str, event_at: str) -> str | None:
        """A claim about the same named result, unless the two name different labs."""
        names = _claimed_result(title)
        if not names:
            return None
        labs, moment = _labs(title), clock.parse(event_at)
        near = [
            (abs(clock.parse(at) - moment), dev_id)
            for dev_id, (other, their_labs, at) in self.results.items()
            if names & other and not (labs and their_labs and not labs & their_labs)
        ]
        best = min(near, default=None)
        return best[1] if best and best[0] <= self.RESULT_WINDOW else None

    def _same_words(self, title: str, event_at: str) -> str | None:
        tokens = title_tokens(title)
        if len(tokens) < 3:
            return None
        counts: dict[str, int] = {}
        for token in tokens:
            for dev_id in self.by_token.get(token, ()):
                counts[dev_id] = counts.get(dev_id, 0) + 1
        moment = clock.parse(event_at)
        best, best_score = None, 0.0
        for dev_id, shared in counts.items():
            other, kind, at = self.entries[dev_id]
            when = clock.parse(at)
            if shared < 3 or kind in ("paper", "repo") or not when or abs(when - moment) > self.WINDOW:
                continue
            # Different version numbers ("3.8" vs "4") are different releases.
            if {t for t in tokens if any(c.isdigit() for c in t)} ^ {
                t for t in other if any(c.isdigit() for c in t)
            }:
                continue
            score = jaccard(tokens, other)
            if score >= 0.6 and score > best_score:
                best, best_score = dev_id, score
        return best


def item_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["raw"] = json.loads(data.pop("raw_json", "{}") or "{}")
    data["engagement"] = json.loads(data.pop("engagement_json", "{}") or "{}")
    return data


def items_of(conn: sqlite3.Connection, dev_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT i.*, di.role, di.independent, di.basis, di.suggested, di.added_at FROM development_items di "
        "JOIN items i ON i.id=di.item_id WHERE di.development_id=? ORDER BY di.added_at, i.id",
        (dev_id,),
    )
    return [item_dict(row) for row in rows]


def add_version(conn: sqlite3.Connection, dev_id: str, change: str, snapshot: dict | None = None) -> str:
    version_id = new_id("ver")
    conn.execute(
        "INSERT INTO development_versions(id, development_id, at, change, snapshot_json) VALUES (?,?,?,?,?)",
        (version_id, dev_id, clock.now_iso(), change, json.dumps(snapshot or {})),
    )
    return version_id


def _authority(item: dict, official: bool) -> int:
    base = AUTHORITY.get(item["item_type"], 1)
    if item["platform"] == "openrouter":
        base = 3  # a reseller's listing, not the developer's announcement
    return base + (2 if official else 0)


def speaker(item: dict) -> str:
    """Who is speaking: a post is its poster, not the page it links to."""
    if item["platform"] in classify.SOCIAL_PLATFORMS:
        return f"{item['platform']}:{item['author'] or item['native_id']}"
    return publisher(item["canonical_url"])


def role_for(item: dict, primary: dict, existing: list[dict]) -> tuple[str, int]:
    """(role, independent) of a new item joining a development."""
    text = f"{item['title']} {item.get('summary') or ''}"
    same_publisher = speaker(item) == speaker(primary)
    repost = item["platform"] in classify.SOCIAL_PLATFORMS and any(
        item["canonical_url"] == other["canonical_url"] for other in existing
    )
    own_post = item["source_id"] == primary["source_id"]
    if classify.DISPUTE.search(text):
        return "disagreement", int(not repost and not own_post)
    if classify.REPRODUCE.search(text) and classify.CONDITIONS.search(text) and not same_publisher:
        return "replication", 1
    if repost:
        return "repost", 0
    if same_publisher or own_post:
        return ("update" if own_post else "repost"), 0
    return "coverage", 1


def key_lookup(conn: sqlite3.Connection, keys: list[str]) -> str | None:
    for key in keys:
        row = conn.execute(
            "SELECT k.development_id FROM development_keys k JOIN developments d ON d.id=k.development_id "
            "WHERE k.key=? AND d.status='active'",
            (key,),
        ).fetchone()
        if row:
            return row[0]
    return None


def bind_keys(conn: sqlite3.Connection, dev_id: str, keys: list[str]) -> None:
    for key in keys:
        conn.execute(
            "INSERT OR IGNORE INTO development_keys(key, development_id) VALUES (?,?)", (key, dev_id)
        )


def create(conn: sqlite3.Connection, item: dict, keys: list[str]) -> str:
    dev_id = new_id("dev")
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO developments(id, kind, title, primary_url, primary_item_id, published_at, "
        "first_seen_at, last_updated_at, event_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            dev_id,
            "other",
            item["title"],
            item["canonical_url"],
            item["id"],
            item["published_at"],
            now,
            now,
            item["published_at"] or now,
        ),
    )
    conn.execute(
        "INSERT INTO development_items(development_id, item_id, role, independent, basis, suggested, added_at) "
        "VALUES (?,?,'origin',0,'origin',0,?)",
        (dev_id, item["id"], now),
    )
    bind_keys(conn, dev_id, keys)
    return dev_id


def attach(
    conn: sqlite3.Connection, dev_id: str, item: dict, keys: list[str], basis: str, orgs: dict[str, str]
) -> None:
    existing = items_of(conn, dev_id)
    primary = next((i for i in existing if i["role"] == "origin"), existing[0] if existing else item)
    role, independent = role_for(item, primary, existing)
    new_official = classify.official_company(item["canonical_url"], orgs)[0] and item["platform"] not in (
        classify.SOCIAL_PLATFORMS
    )
    old_official = classify.official_company(primary["canonical_url"], orgs)[0] and primary[
        "platform"
    ] not in (classify.SOCIAL_PLATFORMS)
    if _authority(item, new_official) > _authority(primary, old_official) and role not in (
        "disagreement",
        "replication",
    ):
        demoted = "repost" if primary["canonical_url"] == item["canonical_url"] else "coverage"
        conn.execute(
            "UPDATE development_items SET role=?, independent=? WHERE development_id=? AND item_id=?",
            (demoted, int(demoted == "coverage"), dev_id, primary["id"]),
        )
        role, independent = "origin", 0
    conn.execute(
        "INSERT INTO development_items(development_id, item_id, role, independent, basis, suggested, added_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (dev_id, item["id"], role, independent, basis, int(basis == "similarity"), clock.now_iso()),
    )
    bind_keys(conn, dev_id, keys)
    label = "Suggested match" if basis == "similarity" else "Added"
    add_version(conn, dev_id, f"{label}: {role} from {urlsplit(item['url']).hostname}")


# --- owner actions -----------------------------------------------------------------


def _active(conn: sqlite3.Connection, dev_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM developments WHERE id=? AND status='active'", (dev_id,)).fetchone()
    if not row:
        raise ApiError(404, "not_found", "That development no longer exists or was merged.")
    return row


def _fix_origin(conn: sqlite3.Connection, dev_id: str) -> None:
    rows = items_of(conn, dev_id)
    if rows and not any(r["role"] == "origin" for r in rows):
        best = max(rows, key=lambda r: (AUTHORITY.get(r["item_type"], 1), r["published_at"] or ""))
        conn.execute(
            "UPDATE development_items SET role='origin', independent=0 WHERE development_id=? AND item_id=?",
            (dev_id, best["id"]),
        )


def _move(conn: sqlite3.Connection, items: list[dict], target: str, role: str | None = None) -> None:
    for item in items:
        conn.execute(
            "UPDATE development_items SET development_id=?, role=?, independent=?, basis=?, suggested=0 "
            "WHERE item_id=?",
            (
                target,
                role or item["role"],
                item["independent"],
                "owner" if role else item["basis"],
                item["id"],
            ),
        )


def merge(conn: sqlite3.Connection, ids: list[str]) -> str:
    ids = list(dict.fromkeys(ids))
    if len(ids) < 2:
        raise ApiError(422, "invalid", "Choose at least two different developments to merge.")
    rows = [_active(conn, i) for i in ids]
    target, others = rows[0]["id"], [r["id"] for r in rows[1:]]
    moved = []
    for other in others:
        items = items_of(conn, other)
        keys = [
            r[0] for r in conn.execute("SELECT key FROM development_keys WHERE development_id=?", (other,))
        ]
        moved.append(
            {
                "development_id": other,
                "items": [
                    {k: i[k] for k in ("id", "role", "independent", "basis", "suggested")} for i in items
                ],
                "keys": keys,
            }
        )
        for item in items:
            role = "coverage" if item["role"] == "origin" else item["role"]
            _move(conn, [{**item, "independent": int(role == "coverage")}], target, role)
        conn.execute("UPDATE development_keys SET development_id=? WHERE development_id=?", (target, other))
        conn.execute("UPDATE developments SET status='merged', merged_into=? WHERE id=?", (target, other))
    add_version(conn, target, f"Merged {len(others)} development(s) by you", {"op": "merge", "moved": moved})
    return target


def split(conn: sqlite3.Connection, dev_id: str, item_ids: list[str]) -> str:
    _active(conn, dev_id)
    items = items_of(conn, dev_id)
    chosen = [i for i in items if i["id"] in set(item_ids)]
    if len(chosen) != len(set(item_ids)):
        raise ApiError(422, "invalid", "Some of those sources are not part of this development.")
    if len(chosen) >= len(items):
        raise ApiError(422, "invalid", "Leave at least one source on the original development.")
    keys = []
    remaining_keys = set()
    for item in items:
        (keys.extend if item in chosen else remaining_keys.update)(strong_keys(item))
    keys = [k for k in dict.fromkeys(keys) if k not in remaining_keys]
    seed = max(chosen, key=lambda r: (AUTHORITY.get(r["item_type"], 1), r["published_at"] or ""))
    before = [{k: i[k] for k in ("id", "role", "independent", "basis", "suggested")} for i in chosen]
    conn.execute("DELETE FROM development_items WHERE item_id=?", (seed["id"],))
    for key in keys:
        conn.execute("DELETE FROM development_keys WHERE key=? AND development_id=?", (key, dev_id))
    new_dev = create(conn, seed, keys)
    for item in chosen:
        if item["id"] != seed["id"]:
            _move(conn, [item], new_dev, "coverage")
    _fix_origin(conn, dev_id)
    snapshot = {"op": "split", "new_id": new_dev, "items": before, "keys": keys}
    add_version(conn, dev_id, f"Split {len(chosen)} source(s) into a separate development", snapshot)
    add_version(conn, new_dev, "Split from another development by you")
    return new_dev


def undoable(conn: sqlite3.Connection, dev_id: str) -> tuple[str, dict] | None:
    undone = set()
    for row in conn.execute(
        "SELECT id, snapshot_json FROM development_versions WHERE development_id=? ORDER BY at DESC, id DESC",
        (dev_id,),
    ):
        snapshot = json.loads(row["snapshot_json"] or "{}")
        if snapshot.get("op") == "undo":
            undone.add(snapshot.get("of"))
        elif snapshot.get("op") in ("merge", "split") and row["id"] not in undone:
            return row["id"], snapshot
    return None


def undo(conn: sqlite3.Connection, dev_id: str) -> list[str]:
    """Reverse the last merge or split. Returns the developments to refresh."""
    _active(conn, dev_id)
    found = undoable(conn, dev_id)
    if not found:
        raise ApiError(409, "conflict", "There is no merge or split to undo.")
    version_id, snapshot = found
    affected = [dev_id]
    if snapshot["op"] == "merge":
        for part in snapshot["moved"]:
            other = part["development_id"]
            conn.execute("UPDATE developments SET status='active', merged_into=NULL WHERE id=?", (other,))
            for item in part["items"]:
                conn.execute(
                    "UPDATE development_items SET development_id=?, role=?, independent=?, basis=?, "
                    "suggested=? WHERE item_id=?",
                    (other, item["role"], item["independent"], item["basis"], item["suggested"], item["id"]),
                )
            for key in part["keys"]:
                conn.execute("UPDATE development_keys SET development_id=? WHERE key=?", (other, key))
            affected.append(other)
    else:
        new_dev = snapshot["new_id"]
        for item in snapshot["items"]:
            conn.execute(
                "UPDATE development_items SET development_id=?, role=?, independent=?, basis=?, suggested=? "
                "WHERE item_id=?",
                (dev_id, item["role"], item["independent"], item["basis"], item["suggested"], item["id"]),
            )
        conn.execute("UPDATE development_keys SET development_id=? WHERE development_id=?", (dev_id, new_dev))
        conn.execute("UPDATE developments SET status='merged', merged_into=? WHERE id=?", (dev_id, new_dev))
        affected.append(new_dev)
    for target in affected:
        _fix_origin(conn, target)
    add_version(conn, dev_id, "Undid the last merge or split", {"op": "undo", "of": version_id})
    return affected
