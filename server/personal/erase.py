"""Deleting personal data, then recomputing every derived number from what is left."""

from __future__ import annotations

import sqlite3
from collections import Counter

from server import search, settings_store, taxonomy
from server.errors import ApiError
from server.personal import (
    activities,
    conversations,
    experiments,
    knowledge,
    library,
    projects,
    store,
    uploads,
)

SCOPES = ("conversations", "activities", "projects", "experiments", "resources", "knowledge")


def recompute(conn: sqlite3.Connection) -> None:
    """Rebuild derived knowledge state from the remaining records."""
    knowledge.recompute(conn)


def _ids(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[0] for r in conn.execute(f"SELECT id FROM {table}").fetchall()]


def _conversations(conn, affected: Counter) -> None:
    for conversation_id in _ids(conn, "conversations"):
        affected.update(conversations.delete_rows(conn, conversation_id))
    affected["import_uploads"] += uploads.delete_all(conn)  # deletes the files too
    for table in ("import_previews", "import_results"):
        affected[table] += conn.execute(f"DELETE FROM {table}").rowcount


def _activities(conn, affected: Counter) -> None:
    affected["activities"] += activities.remove(conn, "1", ())
    affected["evidence"] += conn.execute("DELETE FROM evidence WHERE source_type='activity'").rowcount


def _projects(conn, affected: Counter) -> None:
    for project_id in _ids(conn, "projects"):
        affected.update(projects.delete_rows(conn, project_id))


def _experiments(conn, affected: Counter) -> None:
    for experiment_id in _ids(conn, "experiments"):
        affected.update(experiments.delete_rows(conn, experiment_id))


def _resources(conn, affected: Counter) -> None:
    for resource_id in _ids(conn, "resources"):
        affected.update(library.delete_rows(conn, resource_id))


def _knowledge(conn, affected: Counter) -> None:
    """Forget what the owner stated: overrides, self-reports, manual evidence, custom concepts.

    Evidence that other records still support is rebuilt from them afterwards.
    """
    affected["evidence"] += conn.execute("DELETE FROM evidence").rowcount
    affected["concept_state"] += conn.execute("DELETE FROM concept_state").rowcount
    for (slug,) in conn.execute("SELECT slug FROM concepts WHERE custom=1").fetchall():
        search.delete(conn, "concept", slug)
    affected["concepts"] += conn.execute("DELETE FROM concepts WHERE custom=1").rowcount
    for concept in taxonomy.concepts():
        conn.execute(
            "UPDATE concepts SET in_curriculum=? WHERE slug=?",
            (int(concept["in_curriculum"]), concept["slug"]),
        )
    settings_store.update(conn, {"curriculum": []})


_ERASERS = {
    "conversations": _conversations,
    "activities": _activities,
    "projects": _projects,
    "experiments": _experiments,
    "resources": _resources,
    "knowledge": _knowledge,
}


def erase(conn: sqlite3.Connection, scope: str) -> dict[str, int]:
    """Delete one personal scope ("personal" or "all" means every one); returns counts per table."""
    wanted = SCOPES if scope in ("all", "personal") else (scope,)
    if any(w not in _ERASERS for w in wanted):
        raise ApiError(422, "invalid", "Unknown data scope.", fields={"scope": "Unknown."})
    store.ensure_concepts(conn)
    affected: Counter = Counter()
    for name in wanted:
        _ERASERS[name](conn, affected)
    recompute(conn)
    return {table: number for table, number in affected.items() if number}
