"""Owner corrections and additions: model facts and capability records (SPEC §4, invariant 5)."""

import json
import re
import sqlite3
from urllib.parse import urlsplit

from server import clock
from server.errors import ApiError, not_found
from server.ids import new_id
from server.intel import entities, modelsdb
from server.intel.urls import safe_canonical

# ModelPatch field -> facts key in modelsdb
MODEL_FIELDS = {
    "version": "version",
    "release_date": "release_date",
    "architecture": "architecture",
    "open_weights": "open_weights",
    "params_total_b": "params_total_b",
    "params_active_b": "params_active_b",
    "context_input_tokens": "context_input_tokens",
    "context_output_tokens": "context_output_tokens",
    "license": "availability.license",
    "weights_url": "availability.weights_url",
    "vram_gb": "deployment.vram_gb",
    "engines": "deployment.engines",
    "improvements": "improvements",
    "limitations": "limitations",
}


def _https(url: str | None, field: str) -> str:
    clean = safe_canonical(url, upgrade_http=False)
    if not clean:
        raise ApiError(422, "invalid", "Use a public https link.", fields={field: "Use a public https link."})
    return clean


def patch_model(conn: sqlite3.Connection, model_id: str, patch: dict) -> None:
    """Apply an owner correction. A null clears the field and its source."""
    row = conn.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
    if not row:
        raise not_found("Model")
    source_url = _https(patch.pop("source_url"), "source_url")
    source_name = patch.pop("source_name", None) or f"Your correction, citing {urlsplit(source_url).hostname}"
    if patch.get("release_date") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", patch["release_date"]):
        raise ApiError(422, "invalid", "Use a date like 2026-12-31.", fields={"release_date": "YYYY-MM-DD"})
    if patch.get("weights_url"):
        patch["weights_url"] = _https(patch["weights_url"], "weights_url")
    name = patch.pop("name", None)
    if name:
        conn.execute("UPDATE models SET name=? WHERE id=?", (name, model_id))
    categories = patch.pop("categories", None)
    if categories is not None:
        conn.execute("UPDATE models SET categories_json=? WHERE id=?", (json.dumps(categories), model_id))
    facts = json.loads(row["facts_json"])
    now = clock.now_iso()
    for field, value in patch.items():
        key = MODEL_FIELDS[field]
        group, _, leaf = key.partition(".")
        if leaf:
            stored = json.loads(
                conn.execute(f"SELECT {group}_json FROM models WHERE id=?", (model_id,)).fetchone()[0]
            )
            stored.pop(leaf, None)
            if value is not None:
                stored[leaf] = value
            conn.execute(f"UPDATE models SET {group}_json=? WHERE id=?", (json.dumps(stored), model_id))
        else:
            conn.execute(f"UPDATE models SET {key}=? WHERE id=?", (value, model_id))
        # The owner's entry wins over every feed, including when it says "unknown".
        facts[key] = {
            "source_url": source_url,
            "source_name": source_name,
            "retrieved_at": now,
            "kind": "reported",
            "priority": modelsdb.PRIORITY["owner"],
        }
    conn.execute(
        "UPDATE models SET facts_json=?, updated_at=? WHERE id=?", (json.dumps(facts), now, model_id)
    )
    modelsdb.index(conn, model_id)


def save_capability(conn: sqlite3.Connection, body: dict, capability_id: str | None = None) -> str:
    """Create or edit a capability. Credibility follows the evidence class, never the owner's wish."""
    body = {k: v for k, v in body.items() if v is not None or capability_id}
    if body.get("demo_url"):
        body["demo_url"] = _https(body["demo_url"], "demo_url")
    for entry in body.get("reproductions") or []:
        entry["url"] = _https(entry["url"], "reproductions")
    if "reproductions" in body:
        body["reproductions_json"] = json.dumps(body.pop("reproductions") or [])
    for key in ("category", "evidence", "title", "reproduced", "previous_models"):
        if key in body and body[key] is None:
            del body[key]
    now = clock.now_iso()
    if body.get("evidence"):
        body["credibility"], body["credibility_reason"] = entities.CREDIBILITY[body["evidence"]]
    if capability_id is None:
        capability_id = new_id("cap")
        values = {"category": "new_capability", "evidence": "unverified", **body}
        values["credibility"], values["credibility_reason"] = entities.CREDIBILITY[values["evidence"]]
        conn.execute(
            f"INSERT INTO capabilities(id, owner_edited, created_at, updated_at, {', '.join(values)}) "
            f"VALUES (?,1,?,?,{','.join('?' * len(values))})",
            (capability_id, now, now, *values.values()),
        )
    else:
        if not conn.execute("SELECT 1 FROM capabilities WHERE id=?", (capability_id,)).fetchone():
            raise not_found("Capability")
        if body:
            conn.execute(
                f"UPDATE capabilities SET {', '.join(k + '=?' for k in body)}, owner_edited=1, updated_at=? "
                "WHERE id=?",
                (*body.values(), now, capability_id),
            )
    entities.index_capability(conn, capability_id)
    return capability_id
