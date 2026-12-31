"""AI dependency: how much of the recorded work was handed to AI (SPEC §1.5).

Every number is an estimate from the conversations the owner imported and the activities
recorded. The owner corrects it through findings, activity `ai_assisted`, and the
project's own AI-share value.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from datetime import date, timedelta

from server.errors import ApiError
from server.personal import store

DELEGATIONS = ("research", "planning", "coding", "debugging", "writing", "other")
MIN_SIGNALS = 5  # below this a project share is not estimated


def _counts(conn: sqlite3.Connection, project_id: str) -> tuple[int, int]:
    """(handed to AI, done independently) signals recorded for one project."""
    base = (
        "SELECT count(*) FROM findings f JOIN conversations c ON c.id=f.conversation_id "
        f"WHERE c.project_id=? AND f.status != 'rejected' AND c.id NOT IN {store.SUPERSEDED} AND "
    )
    delegated = conn.execute(base + "f.kind='delegated_task'", (project_id,)).fetchone()[0]
    own = conn.execute(
        base + "(f.kind='independent_insight' OR (f.kind='decision' AND f.basis NOT LIKE 'decision.after%'))",
        (project_id,),
    ).fetchone()[0]
    for assisted, number in conn.execute(
        "SELECT ai_assisted, count(*) FROM activities WHERE project_id=? AND source='manual' "
        "GROUP BY ai_assisted",
        (project_id,),
    ):
        if assisted in ("some", "most"):
            delegated += number
        elif assisted == "none":
            own += number
    return delegated, own


def project_share(conn: sqlite3.Connection, project_id: str) -> tuple[float | None, str]:
    delegated, own = _counts(conn, project_id)
    total = delegated + own
    basis = (
        f"{delegated} task(s) handed to AI or AI-assisted activities and {own} of your own decisions, "
        "findings or unaided activities recorded for this project."
    )
    if total < MIN_SIGNALS:
        return None, f"Not enough records to estimate (needs {MIN_SIGNALS}). {basis}"
    return round(delegated / total, 2), f"Estimate: share of recorded work handed to AI. {basis}"


def week_of(day: str) -> str:
    """The Monday of the ISO week, as a date."""
    value = date.fromisoformat(day)
    return (value - timedelta(days=value.weekday())).isoformat()


def report(conn: sqlite3.Connection, start: str | None = None, end: str | None = None) -> dict:
    last = store.parse_day(end) or date.fromisoformat(store.today(conn))
    first = store.parse_day(start) or last - timedelta(days=89)
    if first > last:
        raise ApiError(422, "invalid", "The start date is after the end date.", fields={"from": "Too late."})
    low, high = store.utc_range(conn, first.isoformat(), last.isoformat())
    window = (low, high)

    talks = conn.execute(
        "SELECT id, origin, model, COALESCE(started_at, imported_at) AS at FROM conversations "
        f"WHERE at >= ? AND at < ? AND id NOT IN {store.SUPERSEDED} ORDER BY at",
        window,
    ).fetchall()
    ids = {t["id"]: t for t in talks}
    by_model: dict[tuple, dict] = {}
    weeks: dict[str, Counter] = {}
    for talk in talks:
        entry = by_model.setdefault(
            (talk["origin"], talk["model"]),
            {"origin": talk["origin"], "model": talk["model"], "conversations": 0, "purposes": Counter()},
        )
        entry["conversations"] += 1
        weeks.setdefault(week_of(store.day_of(conn, talk["at"])), Counter())["conversations"] += 1

    delegated = dict.fromkeys(DELEGATIONS, 0)
    suggestions = Counter()
    decisions = 0
    transfers: dict[tuple[str, str], dict] = {}
    for finding in conn.execute("SELECT * FROM findings WHERE status != 'rejected' ORDER BY rowid"):
        talk = ids.get(finding["conversation_id"])
        if not talk:
            continue
        key = (talk["origin"], talk["model"])
        week = weeks[week_of(store.day_of(conn, talk["at"]))]
        kind = finding["kind"]
        if kind == "delegated_task":
            purpose = finding["delegation"] or "other"
            delegated[purpose] = delegated.get(purpose, 0) + 1
            by_model[key]["purposes"][purpose] += 1
            week["delegated"] += 1
        elif kind == "question":
            by_model[key]["purposes"]["questions"] += 1
        elif kind == "independent_insight":
            week["independent"] += 1
        elif kind == "decision" and not finding["basis"].startswith("decision.after"):
            decisions += 1
            week["independent"] += 1
        elif kind == "questioned_suggestion":
            suggestions["questioned"] += 1
        elif kind == "verified_suggestion":
            suggestions["verified"] += 1
        elif kind == "accepted_without_question":
            suggestions["accepted_directly"] += 1
        elif kind == "prompt_transfer":
            source = re.match(r"transfer\.\w+: from (\w+)", finding["basis"])
            pair = (source[1] if source else "unknown", talk["origin"])
            entry = transfers.setdefault(pair, {"from": pair[0], "to": pair[1], "count": 0, "examples": []})
            entry["count"] += 1
            if len(entry["examples"]) < 3:
                ref = store.lookup_ref(conn, "conversation", talk["id"])
                if ref and ref not in entry["examples"]:
                    entry["examples"].append(ref)

    # The denominator for suggestions: AI answers you replied to.
    answered = sum(
        row["conversation_id"] in ids
        for row in conn.execute(
            "SELECT a.conversation_id FROM turns a JOIN turns u ON u.conversation_id=a.conversation_id "
            "AND u.idx=a.idx+1 WHERE a.role='assistant' AND u.role='user'"
        )
    )

    for row in conn.execute(
        "SELECT day, ai_assisted FROM activities WHERE source != 'conversation' AND day >= ? AND day <= ?",
        (first.isoformat(), last.isoformat()),
    ):
        week = weeks.setdefault(week_of(row["day"]), Counter())
        if row["ai_assisted"] in ("some", "most"):
            week["assisted_activities"] += 1
        elif row["ai_assisted"] == "none":
            week["independent_activities"] += 1
        else:
            week["unknown_activities"] += 1

    by_week = []
    for week in sorted(weeks):
        row = weeks[week]
        known = row["assisted_activities"] + row["independent_activities"]
        by_week.append(
            {
                "week": week,
                "conversations": row["conversations"],
                "delegated": row["delegated"],
                "independent": row["independent"],
                "assisted_activities": row["assisted_activities"],
                "independent_activities": row["independent_activities"],
                "independent_share": round(row["independent_activities"] / known, 2) if known else None,
            }
        )

    heavy = []
    for project in conn.execute("SELECT id, name, ai_share_owner FROM projects ORDER BY rowid"):
        estimate, basis = project_share(conn, project["id"])
        owner = project["ai_share_owner"]
        shown = owner if owner is not None else estimate
        if shown is not None and shown >= 0.5:
            heavy.append(
                {
                    "project": {"id": project["id"], "name": project["name"]},
                    "ai_share": estimate,
                    "basis": basis,
                    "owner_value": owner,
                }
            )

    caveats = [
        (
            f"Estimated from {len(talks)} conversation{'' if len(talks) == 1 else 's'} you imported; you have "
            "not imported every conversation."
        ),
        "Delegation and suggestion counts come from wording rules. Correct any finding to change them.",
        "Weekly independent share uses only activities you marked as AI-assisted or unaided.",
    ]
    unknown = sum(w["unknown_activities"] for w in weeks.values())
    if unknown:
        caveats.append(f"{unknown} activities with unknown AI help are left out of the independent share.")
    return {
        "from": first.isoformat(),
        "to": last.isoformat(),
        "conversations": len(talks),
        "caveats": caveats,
        "by_model": [{**m, "purposes": dict(m["purposes"])} for m in by_model.values()],
        "by_week": by_week,
        "delegated": delegated,
        "independent_decisions": decisions,
        "suggestions": {
            "questioned": suggestions["questioned"],
            "verified": suggestions["verified"],
            "accepted_directly": suggestions["accepted_directly"],
            "of": answered,
        },
        "prompt_transfers": list(transfers.values()),
        "ai_heavy_projects": heavy,
    }
