"""Personal analytics for a week, month or quarter, with the period before it (SPEC §1.9)."""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, timedelta

from server import taxonomy
from server.errors import ApiError
from server.personal import analysis, experiments, knowledge, store

TECH_DOMAINS = ("inference", "gpu-computing", "engineering", "distributed-computing", "ai-agents")
PRACTICAL = ("worked", "built", "experimented", "solved")
THEORY = ("researched", "studied", "concept")


def bounds(period: str, anchor: date) -> tuple[date, date, date, date]:
    """(from, to, previous from, previous to) as calendar days containing `anchor`."""
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6), start - timedelta(days=7), start - timedelta(days=1)
    months = 1 if period == "month" else 3
    first_month = anchor.month if months == 1 else 3 * ((anchor.month - 1) // 3) + 1

    def shifted(year: int, month: int, delta: int) -> date:
        index = year * 12 + (month - 1) + delta
        return date(index // 12, index % 12 + 1, 1)

    start = date(anchor.year, first_month, 1)
    end = shifted(start.year, start.month, months) - timedelta(days=1)
    return start, end, shifted(start.year, start.month, -months), start - timedelta(days=1)


def _concept_counts(evidence: list[dict]) -> Counter:
    """Distinct records per concept where you did something with it (an AI mention is not counted)."""
    seen = {
        (r["concept_slug"], r["source_type"], r["source_id"])
        for r in evidence
        if r["strength"] != "inferred" or r["kind"] in knowledge.ENGAGED
    }
    return Counter(slug for slug, _, _ in seen)


def _status_counts(by_concept: dict[str, list], concepts: dict, domain: str, before: str) -> dict[str, int]:
    counts = dict.fromkeys(knowledge.STATUSES, 0)
    for slug, concept in concepts.items():
        if concept["domain"] == domain:
            rows = [r for r in by_concept.get(slug, []) if r["at"] < before]
            counts[knowledge.project(rows)["status"]] += 1
    return counts


def _common_questions(rows: list[sqlite3.Row], concepts: dict) -> list[dict]:
    groups: list[dict] = []
    for row in rows[:500]:
        group = next((g for g in groups if analysis.similar(g["text"], row["text"])), None)
        if group:
            group["count"] += 1
        else:
            concept = concepts.get(row["concept_slug"])
            groups.append(
                {"text": row["text"], "count": 1, "concept": store.ref(concept) if concept else None}
            )
    return sorted(groups, key=lambda g: -g["count"])[:8]


def analytics(conn: sqlite3.Connection, period: str, anchor: str | None = None) -> dict:
    today = date.fromisoformat(store.today(conn))
    if anchor and not store.parse_day(anchor):
        raise ApiError(422, "invalid", "Use a date like 2026-12-31.", fields={"anchor": "Invalid date."})
    start, end, previous_start, previous_end = bounds(period, store.parse_day(anchor) or today)
    low, high = store.utc_range(conn, start.isoformat(), end.isoformat())
    previous_low, previous_high = store.utc_range(conn, previous_start.isoformat(), previous_end.isoformat())
    concepts = store.concept_map(conn)
    evidence = [dict(r) for r in conn.execute("SELECT * FROM evidence")]
    now_counts = _concept_counts([r for r in evidence if low <= r["at"] < high])
    then_counts = _concept_counts([r for r in evidence if previous_low <= r["at"] < previous_high])

    def topic(slug: str, count: int) -> dict:
        return {"concept": store.ref(concepts[slug]), "count": count, "previous": then_counts.get(slug, 0)}

    ranked = [s for s, _ in sorted(now_counts.items(), key=lambda p: (-p[1], p[0])) if s in concepts]
    deltas = {
        s: now_counts.get(s, 0) - then_counts.get(s, 0) for s in {*now_counts, *then_counts} if s in concepts
    }

    def movers(sign: int) -> list[dict]:
        picked = sorted((s for s in deltas if deltas[s] * sign > 0), key=lambda s: (-abs(deltas[s]), s))[:5]
        return [{"concept": store.ref(concepts[s]), "delta": deltas[s]} for s in picked]

    talks = (
        "SELECT origin, model FROM conversations WHERE COALESCE(started_at, imported_at) >= ? "
        f"AND COALESCE(started_at, imported_at) < ? AND id NOT IN {store.SUPERSEDED}"
    )
    models = Counter((r["model"] or r["origin"], r["origin"]) for r in conn.execute(talks, (low, high)))
    models_before = Counter(
        (r["model"] or r["origin"], r["origin"]) for r in conn.execute(talks, (previous_low, previous_high))
    )

    questions = conn.execute(
        "SELECT f.text, f.concept_slug FROM findings f JOIN conversations c ON c.id=f.conversation_id "
        "WHERE f.kind='question' AND f.status != 'rejected' AND COALESCE(c.started_at, c.imported_at) >= ? "
        f"AND COALESCE(c.started_at, c.imported_at) < ? AND c.id NOT IN {store.SUPERSEDED}",
        (low, high),
    ).fetchall()

    activity = [
        dict(r)
        for r in conn.execute(
            "SELECT day, kind, ai_assisted, project_id FROM activities WHERE day >= ? AND day <= ?",
            (start.isoformat(), end.isoformat()),
        )
    ]
    per_project = Counter(a["project_id"] for a in activity if a["project_id"])
    active_projects = [
        {"project": ref, "activities": n}
        for pid, n in per_project.most_common(8)
        if (ref := store.project_ref(conn, pid))
    ]
    elapsed = max(0, (min(end, today) - start).days + 1)
    research_days = {a["day"] for a in activity if a["kind"] in ("researched", "studied")}

    by_domain = []
    for domain in taxonomy.domains():
        mine = [c for c in concepts.values() if c["domain"] == domain["id"]]
        by_domain.append(
            {
                "domain": domain["id"],
                "of": len(mine),
                "demonstrated": sum(1 for c in mine if c["demonstrated"]),
                "unexplored": sum(1 for c in mine if c["status"] == "unexplored"),
            }
        )
    by_concept: dict[str, list] = {}
    for row in evidence:
        by_concept.setdefault(row["concept_slug"], []).append(row)
    growth = []
    for domain in taxonomy.domains():
        before = _status_counts(by_concept, concepts, domain["id"], low)
        after = _status_counts(by_concept, concepts, domain["id"], high)
        if before != after or after["unexplored"] < sum(after.values()):
            growth.append({"domain": domain["id"], "before": before, "after": after})

    selected = store.curriculum(conn, concepts)
    explored = ("explored", "understood", "applied", "implemented", "verified")
    return {
        "period": period,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "previous_from": previous_start.isoformat(),
        "previous_to": previous_end.isoformat(),
        "top_topics": [topic(s, now_counts[s]) for s in ranked[:8]],
        "top_technologies": [
            {"name": concepts[s]["name"], "count": now_counts[s], "previous": then_counts.get(s, 0)}
            for s in ranked
            if concepts[s]["domain"] in TECH_DOMAINS
        ][:8],
        "top_models": [
            {
                "model": name,
                "origin": origin,
                "conversations": n,
                "previous": models_before.get((name, origin), 0),
            }
            for (name, origin), n in models.most_common(8)
        ],
        "common_questions": _common_questions(questions, concepts),
        "active_projects": active_projects,
        "strongest_domains": [
            {"domain": d["domain"], "demonstrated": d["demonstrated"], "of": d["of"]}
            for d in sorted(by_domain, key=lambda d: (-d["demonstrated"] / max(1, d["of"]), d["domain"]))
            if d["demonstrated"]
        ][:5],
        "least_explored": [
            {"domain": d["domain"], "unexplored": d["unexplored"], "of": d["of"]}
            for d in sorted(by_domain, key=lambda d: (-d["unexplored"] / max(1, d["of"]), d["domain"]))
        ][:5],
        "growth_by_domain": growth,
        "interests": {"rising": movers(1), "falling": movers(-1)},
        "research_consistency": {"active_days": len(research_days), "days": elapsed},
        "practical_vs_theoretical": {
            "practical": sum(1 for a in activity if a["kind"] in PRACTICAL),
            "theoretical": sum(1 for a in activity if a["kind"] in THEORY),
        },
        "assisted_vs_independent": {
            "assisted": sum(1 for a in activity if a["ai_assisted"] in ("some", "most")),
            "independent": sum(1 for a in activity if a["ai_assisted"] == "none"),
            "unknown": sum(1 for a in activity if a["ai_assisted"] not in ("some", "most", "none")),
        },
        "curriculum": {
            "selected": len(selected),
            "explored_or_above": sum(1 for s in selected if concepts[s]["status"] in explored),
            "demonstrated": sum(1 for s in selected if concepts[s]["demonstrated"]),
        },
        "milestones": _milestones(conn, concepts, by_concept, low, high),
    }


def _milestones(conn, concepts: dict, by_concept: dict, low: str, high: str) -> list[dict]:
    """First demonstrated record for a concept, finished projects, and new personal bests."""
    out = []
    for slug, rows in by_concept.items():
        shown = [r for r in rows if r["strength"] == "demonstrated"]
        if not shown or slug not in concepts:
            continue
        first = min(shown, key=lambda r: r["at"])
        if low <= first["at"] < high:
            out.append(
                {
                    "at": first["at"],
                    "title": f"First practical record for {concepts[slug]['name']}",
                    "ref": store.entity_ref("concept", slug, concepts[slug]["name"]),
                }
            )
    for row in conn.execute(
        "SELECT e.at, p.id, p.name FROM project_events e JOIN projects p ON p.id=e.project_id "
        "WHERE e.kind='status_change' AND e.title LIKE '%completed%' AND e.at >= ? AND e.at < ?",
        (low, high),
    ):
        out.append(
            {
                "at": row["at"],
                "title": f"Completed {row['name']}",
                "ref": store.entity_ref("project", row["id"], row["name"]),
            }
        )
    for best in experiments.bests(experiments.all_runs(conn)):
        run = best["run"]
        at = run["run_at"] or run["created_at"]
        if best["runs"] >= 2 and low <= at < high:
            out.append(
                {
                    "at": at,
                    "title": f"Personal best {best['metric'].replace('_', ' ')}: {run['title']}",
                    "ref": store.entity_ref("experiment", run["id"], run["title"]),
                }
            )
    return sorted(out, key=lambda m: m["at"], reverse=True)[:20]
