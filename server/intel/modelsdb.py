"""The models table: every filled field names its source in facts_json; the rest stays null.

A field is only overwritten by a source of equal or higher priority:
owner correction > the developer's model hub > OpenRouter listing > Epoch metadata.
"""

import json
import re
import sqlite3

from server import clock, search
from server.ids import new_id
from server.intel import classify, registry
from server.intel.group import normal_model
from server.intel.textutil import word_pattern

PRIORITY = {"owner": 9, "huggingface": 5, "epoch": 3, "openrouter": 2, "sample": 1}
SOURCE_NAMES = {
    "huggingface": "Hugging Face model hub",
    "openrouter": "OpenRouter listing",
    "epoch": "Epoch AI Benchmarking Hub (CC BY 4.0)",
}
COLUMNS = {
    "version", "release_date", "open_weights", "architecture", "params_total_b", "params_active_b",
    "context_input_tokens", "context_output_tokens", "improvements", "limitations",
}  # fmt: skip
GROUPS = {"capabilities", "speed", "pricing", "deployment", "availability"}


def developer_id(conn: sqlite3.Connection, org: str | None) -> str | None:
    """Company id for a hub or listing organisation; the raw name when no company matches."""
    if not org:
        return None
    mapped = registry.ORG_SLUGS.get(org.lower())
    if mapped:
        return mapped
    lowered = org.lower()
    for row in conn.execute("SELECT id, name, aliases_json, hf_org, github_org FROM companies"):
        names = [row["name"], *json.loads(row["aliases_json"]), row["hf_org"], row["github_org"]]
        for name in names:
            name = (name or "").lstrip("=").lower()
            if name and (lowered == name or lowered.startswith(name + " ")):
                return row["id"]
    return org[:80]


def _find(conn: sqlite3.Connection, name: str, developer: str | None) -> sqlite3.Row | None:
    key = normal_model(name)
    for candidate in (key, f"{developer}:{key}"):
        row = conn.execute("SELECT * FROM models WHERE key=?", (candidate,)).fetchone()
        if row and (not developer or not row["developer_id"] or row["developer_id"] == developer):
            return row
    for row in conn.execute("SELECT * FROM models WHERE aliases_json LIKE ?", (f'%"{key}"%',)):
        if not developer or not row["developer_id"] or row["developer_id"] == developer:
            return row
    return None


def upsert(
    conn: sqlite3.Connection,
    *,
    name: str,
    developer: str | None,
    origin: str,
    url: str,
    facts: dict,
    categories: list[str] | None = None,
    aliases: list[str] | None = None,
    source_name: str | None = None,
) -> str | None:
    """Create or update a model. `facts` maps "column" or "group.field" to a value."""
    key = normal_model(name)
    if len(key) < 3:
        return None
    now = clock.now_iso()
    row = _find(conn, name, developer)
    if row is None:
        if conn.execute("SELECT 1 FROM models WHERE key=?", (key,)).fetchone():
            key = f"{developer}:{key}"
        model_id = new_id("mdl")
        conn.execute(
            "INSERT INTO models(id, key, name, developer_id, first_seen_at, updated_at) VALUES (?,?,?,?,?,?)",
            (model_id, key, name, developer, now, now),
        )
        row = conn.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
    stored = json.loads(row["facts_json"])
    columns: dict = {}
    groups = {g: json.loads(row[f"{g}_json"]) for g in GROUPS}
    priority = PRIORITY.get(origin, 1)
    for field, value in facts.items():
        if value is None or value == "" or value == []:
            continue
        if field in stored and stored[field].get("priority", 0) > priority:
            continue
        group, _, leaf = field.partition(".")
        if leaf and group in GROUPS:
            old = groups[group].get(leaf)
            groups[group][leaf] = value
        elif field in COLUMNS:
            old = row[field]
            columns[field] = value
        else:
            continue
        if old != value or field not in stored:
            stored[field] = {
                "source_url": url,
                "source_name": source_name or SOURCE_NAMES.get(origin, origin),
                "retrieved_at": now,
                "kind": "sample" if origin == "sample" else "reported",
                "priority": priority,
            }
    merged_categories = list(dict.fromkeys([*json.loads(row["categories_json"]), *(categories or [])]))
    known = json.loads(row["aliases_json"])
    new_aliases = list(dict.fromkeys([*known, *(normal_model(a) for a in aliases or [] if a)]))
    changes = {
        **columns,
        "facts_json": json.dumps(stored),
        "categories_json": json.dumps(merged_categories),
        "aliases_json": json.dumps(new_aliases),
        "developer_id": row["developer_id"] or developer,
        **{f"{g}_json": json.dumps(v) for g, v in groups.items()},
    }
    if any(changes[k] != row[k] for k in changes):
        changes["updated_at"] = now
        conn.execute(
            f"UPDATE models SET {', '.join(k + '=?' for k in changes)} WHERE id=?",
            (*changes.values(), row["id"]),
        )
        index(conn, row["id"])
    return row["id"]


def index(conn: sqlite3.Connection, model_id: str) -> None:
    row = conn.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
    company = conn.execute("SELECT name FROM companies WHERE id=?", (row["developer_id"],)).fetchone()
    developer = company[0] if company else row["developer_id"]
    search.upsert(
        conn,
        "model",
        model_id,
        row["name"],
        " ".join(filter(None, [developer, row["architecture"], row["improvements"]])),
        json.loads(row["categories_json"]),
        row["release_date"],
        search.route_for("model", model_id),
    )


def from_hub(conn: sqlite3.Connection, item: dict) -> str | None:
    """A Hugging Face model item. Parameters come from safetensors metadata when present."""
    raw = item["raw"]
    repo_id = raw.get("model_id") or item["title"]
    org, name = repo_id.split("/", 1) if "/" in repo_id else (None, repo_id)
    pipeline = raw.get("pipeline_tag") or ""
    arch_text = f"{raw.get('model_type') or ''} {' '.join(raw.get('architectures') or [])}".lower()
    architecture = "MoE" if "moe" in arch_text else "State-space" if "mamba" in arch_text else None
    params = raw.get("params_total")
    facts = {
        "release_date": (item.get("published_at") or "")[:10] or None,
        "open_weights": True,
        "architecture": architecture,
        "params_total_b": round(params / 1e9, 3) if isinstance(params, int | float) and params > 0 else None,
        "availability.weights_url": item["url"],
        "availability.license": raw.get("license"),
    }
    if pipeline in ("text-generation", "image-text-to-text", "any-to-any"):
        facts["capabilities.text"] = True
    if pipeline in ("image-text-to-text", "any-to-any", "visual-question-answering"):
        facts["capabilities.vision"] = True
    if "audio" in pipeline or "speech" in pipeline:
        facts["capabilities.audio"] = True
    categories = classify.model_categories({**raw, "open_weights": True}, repo_id)
    return upsert(
        conn,
        name=name,
        developer=developer_id(conn, org),
        origin="huggingface",
        url=item["url"],
        facts=facts,
        categories=categories,
        aliases=[repo_id],
    )


def from_listing(conn: sqlite3.Connection, entry: dict) -> str | None:
    """An OpenRouter or Epoch catalogue row."""
    origin = entry["origin"]
    developer = developer_id(conn, entry.get("org"))
    if origin == "epoch":
        facts = {"release_date": entry.get("release_date"), "open_weights": entry.get("open_weights")}
        categories = ["open_weight" if entry.get("open_weights") else "proprietary"]
        if entry.get("open_weights") is None:
            categories = []
    else:
        inputs = entry.get("input_modalities") or []
        parameters = entry.get("parameters") or []
        prices = entry.get("prices") or {}
        facts = {
            "release_date": (entry.get("created_at") or "")[:10] or None,
            "open_weights": entry.get("open_weights"),
            "context_input_tokens": entry.get("context_length"),
            "context_output_tokens": entry.get("max_output"),
            "availability.api": True,
            "pricing.input_per_m": prices.get("input"),
            "pricing.output_per_m": prices.get("output"),
            "pricing.cached_input_per_m": prices.get("cached_input"),
        }
        if inputs:
            facts["capabilities.text"] = "text" in inputs
            facts["capabilities.vision"] = "image" in inputs
            facts["capabilities.audio"] = "audio" in inputs
        if parameters:
            facts["capabilities.tools"] = "tools" in parameters
            facts["capabilities.reasoning"] = "reasoning" in parameters
        categories = classify.model_categories(entry, entry["name"])
    model_id = upsert(
        conn,
        name=entry["name"],
        developer=developer,
        origin=origin,
        url=entry["url"],
        facts=facts,
        categories=categories,
        aliases=[entry.get("listing_id"), entry.get("huggingface_id")],
        source_name="OpenRouter listing" if origin == "openrouter" else None,
    )
    if model_id and entry.get("description"):
        link_previous(conn, model_id, entry["description"], entry["url"])
    return model_id


SUCCESSOR = re.compile(
    r"\b(successor (to|of)|replaces|upgrade (from|over)|next generation of)\s+", re.IGNORECASE
)


def link_previous(conn: sqlite3.Connection, model_id: str, text: str, url: str) -> None:
    """Link the previous generation only where the source's own description says so."""
    match = SUCCESSOR.search(text)
    if not match:
        return
    tail = text[match.end() : match.end() + 80]
    for row in conn.execute("SELECT id, name, developer_id FROM models WHERE id != ?", (model_id,)):
        if len(row["name"]) >= 4 and tail.lower().startswith(row["name"].lower()):
            conn.execute("UPDATE models SET previous_model_id=? WHERE id=?", (row["id"], model_id))
            return


class Names:
    """Find known model names in text."""

    def __init__(self, conn: sqlite3.Connection):
        self.by_name: dict[str, tuple[str, str]] = {}
        for row in conn.execute("SELECT id, name FROM models"):
            name = row["name"]
            # Short or generic names ("Pro", "o3") would match ordinary words.
            if len(name) >= 5 and any(c.isdigit() for c in name):
                self.by_name[name.lower()] = (row["id"], name)
        self.pattern = word_pattern([name for _, name in self.by_name.values()])

    def find(self, text: str) -> list[tuple[str, str]]:
        found = (self.by_name.get(m.group(0).lower()) for m in self.pattern.finditer(text))
        return list(dict.fromkeys(f for f in found if f))[:6]
