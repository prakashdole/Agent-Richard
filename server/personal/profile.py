"""What Richard knows about the owner's interests, for B's personal-relevance factor."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from server import clock, settings_store
from server.personal import store

_WEIGHT = {"encountered": 0.15, "explored": 0.35, "needs_attention": 0.55}
_SOLID = 0.45  # understood or above


def _weight(concept: dict, recent: str) -> float:
    """0..1: status, plus how often and how recently, plus practical use."""
    value = _WEIGHT.get(concept["status"], _SOLID)
    value += 0.08 * min(concept["mentions"], 4)
    if concept["demonstrated"]:
        value += 0.15
    if (concept["last_seen_at"] or "") >= recent:
        value += 0.1
    return round(min(value, 1.0), 2)


def interest_profile(conn: sqlite3.Connection) -> dict:
    concepts = store.concept_map(conn)
    settings = settings_store.stored(conn)
    recent = clock.iso(clock.now() - timedelta(days=30))

    def column(sql: str) -> list[str]:
        return [r[0] for r in conn.execute(sql) if r[0]]

    technologies = [
        name
        for row in conn.execute("SELECT technologies_json FROM projects WHERE status IN ('active','idea')")
        for name in store.loads(row[0], [])
    ]
    experiment_models = column("SELECT DISTINCT model_name FROM experiments")
    open_questions = column(
        "SELECT DISTINCT concept_slug FROM findings WHERE status != 'rejected' AND "
        "kind IN ('unanswered_question','repeated_question')"
    )
    problems = [
        slug
        for row in conn.execute(
            "SELECT concepts_json FROM activities WHERE kind='problem' AND COALESCE(state,'open')='open'"
        )
        for slug in store.loads(row[0], [])
    ]
    return {
        "concept_weights": {
            slug: _weight(c, recent) for slug, c in concepts.items() if c["status"] != "unexplored"
        },
        "followed_topics": settings["followed_topics"],
        "project_technologies": list(dict.fromkeys(technologies)),
        "experiment_models": experiment_models,
        "experiment_engines": column("SELECT DISTINCT engine FROM experiments"),
        "experiment_gpus": column("SELECT DISTINCT gpu FROM experiments"),
        "used_models": list(
            dict.fromkeys(
                [
                    *settings["used_models"],
                    *experiment_models,
                    *column("SELECT DISTINCT model FROM conversations"),
                ]
            )
        ),
        "used_providers": settings["used_providers"],
        "open_question_concepts": list(
            dict.fromkeys(
                [*open_questions, *[s for s, c in concepts.items() if c["status"] == "needs_attention"]]
            )
        ),
        "problem_concepts": list(dict.fromkeys(problems)),
        "watched_companies": column("SELECT id FROM companies WHERE watched=1"),
    }
