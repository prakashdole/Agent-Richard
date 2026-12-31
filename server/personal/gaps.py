"""Knowledge gaps: each one a plain sentence with its numbers (SPEC §1.4). No advice.

The owner is never called a beginner because records are missing. A missing foundation is
reported only on positive evidence of trouble, and a part of a subject only after real volume
(thresholds and reasons: docs/analysis-rules.md). Definitions:
- discussion: a conversation, read or log where the owner engaged with the concept;
- applied record: demonstrated evidence (project, experiment or recorded work);
- trouble: a misunderstanding, confusion or "what is it" question newer than any positive evidence.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, timedelta

from server import clock, taxonomy
from server.personal import analysis, knowledge, store

SOLID = frozenset(("understood", "applied", "implemented", "verified"))
IN_USE = frozenset(("applied", "implemented", "verified"))
UNSEEN = frozenset(("unexplored", "encountered"))
FREQUENT = 3
ENOUGH_DISCUSSIONS, ENOUGH_APPLIED, ENOUGH_DAYS = 5, 2, 2
STALE_DAYS, INDUSTRY_DAYS = 90, 90
THIN = 20  # fewer imported conversations than this is little to go on
QUESTION_KINDS = ("asked", "repeated_question", "unanswered_question")
STUDY_KINDS = ("discussed", "asked", "researched", "studied", "read", "explored_development")


def _times(number: int) -> str:
    return {1: "once", 2: "twice"}.get(number, f"{number} times")


def _records(number: int) -> str:
    return f"{number} record{'' if number == 1 else 's'}"


def _names(concepts: list[dict], limit: int = 3) -> str:
    names = [c["name"] for c in concepts[:limit]]
    if len(concepts) > limit:
        names.append(f"{len(concepts) - limit} more")
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _number(label: str, value: float, basis: str, unit: str | None = None) -> dict:
    return {"label": label, "value": value, "unit": unit, "basis": basis}


def _positive(row: dict) -> bool:
    """Evidence that the owner knows it."""
    return (
        row["strength"] == "demonstrated"
        or row["kind"] in knowledge.RECOVERED
        or (row["strength"] == "self_reported" and row["kind"] != "self_reported_confusion")
    )


class _Context:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.concepts = store.concept_map(conn)
        self.matcher = store.matcher_for(conn)
        self.basics = {c["slug"] for c in taxonomy.concepts() if c["basic"]}
        self.rows: dict[str, list[dict]] = {}
        for row in conn.execute("SELECT * FROM evidence"):
            self.rows.setdefault(row["concept_slug"], []).append(dict(row))
        self.conversations = conn.execute(
            f"SELECT count(*) FROM conversations WHERE id NOT IN {store.SUPERSEDED}"
        ).fetchone()[0]
        self.trouble: dict[str, list[dict]] = {}
        for slug in self.concepts:
            found = self._trouble(slug)
            if found is not None:
                self.trouble[slug] = found
        # Using something puts what it stands on, and the topic it belongs to, in use.
        self.implied = self.closure(
            s for s, c in self.concepts.items() if c["demonstrated"] or c["status"] in IN_USE
        )
        self.projects = []
        for row in conn.execute("SELECT * FROM projects WHERE status IN ('active','idea')"):
            slugs = {
                s for name in store.loads(row["technologies_json"], []) for s in self.matcher.match(name)
            }
            slugs |= {
                s
                for item in conn.execute(
                    "SELECT concepts_json FROM activities WHERE project_id=?", (row["id"],)
                )
                for s in store.loads(item[0], [])
            }
            self.projects.append((row["id"], row["name"], slugs))

    def _trouble(self, slug: str) -> list[dict] | None:
        """Unresolved signs that the owner does not know a concept; None when there are none."""
        owner = self.concepts[slug]["owner_status"]
        if owner in SOLID:
            return None
        rows = self.rows.get(slug, [])
        recovered = max((r["at"] for r in rows if _positive(r)), default="")
        found = [
            r
            for r in rows
            if r["at"] > recovered
            and (
                r["kind"] in knowledge.CONFUSED
                or (r["kind"] in QUESTION_KINDS and analysis.asks_what(r["note"] or "", slug, self.matcher))
            )
        ]
        return found if found or owner == "needs_attention" else None

    def understood(self, slug: str) -> bool:
        concept = self.concepts[slug]
        return slug not in self.trouble and (
            concept["status"] in SOLID
            or bool(concept["demonstrated"])
            or any(_positive(r) for r in self.rows.get(slug, []))
        )

    def discussions(self, slug: str) -> set[tuple]:
        return {
            (r["source_type"], r["source_id"])
            for r in self.rows.get(slug, [])
            if r["strength"] == "inferred" and r["kind"] in knowledge.ENGAGED
        }

    def applied(self, slug: str) -> set[tuple]:
        return {
            (r["source_type"], r["source_id"])
            for r in self.rows.get(slug, [])
            if r["strength"] == "demonstrated"
        }

    def days(self, slug: str) -> set[str]:
        return {
            store.day_of(self.conn, r["at"])
            for r in self.rows.get(slug, [])
            if r["strength"] == "demonstrated" or r["kind"] in knowledge.ENGAGED
        }

    def closure(self, slugs) -> set[str]:
        """Every prerequisite and parent topic of `slugs`, at any depth."""
        out: set[str] = set()
        queue = list(slugs)
        while queue:
            concept = self.concepts.get(queue.pop())
            if not concept:
                continue
            for other in [*concept["prerequisites"], concept["parent_slug"]]:
                if other in self.concepts and other not in out:
                    out.add(other)
                    queue.append(other)
        return out

    def ref(self, slug: str) -> dict:
        return store.entity_ref("concept", slug, self.concepts[slug]["name"])

    def project_refs(self, slugs: set[str]) -> list[dict]:
        return [store.entity_ref("project", pid, name) for pid, name, mine in self.projects if mine & slugs][
            :3
        ]

    def blocks(self, slug: str) -> list[dict]:
        """Concepts you use that depend on this one, then projects touching either."""
        dependents = [s for s, c in self.concepts.items() if slug in c["prerequisites"]]
        used = [s for s in dependents if self.applied(s) or self.concepts[s]["mentions"] >= FREQUENT]
        return [self.ref(s) for s in used[:4]] + self.project_refs({slug, *dependents})

    def evidence(self, *slugs: str) -> list[dict]:
        out: list[dict] = []
        for slug in slugs:
            for row in sorted(self.rows.get(slug, []), key=lambda r: r["at"], reverse=True)[:4]:
                ref = store.lookup_ref(self.conn, row["source_type"], row["source_id"])
                if ref and ref not in out:
                    out.append(ref)
        return out[:5]

    def gap(
        self,
        kind: str,
        slug: str | None,
        title: str,
        sentence: str,
        numbers,
        *,
        domain=None,
        blocks=None,
        evidence=None,
    ) -> dict:
        concept = self.concepts.get(slug) if slug else None
        return {
            "id": f"gap_{kind}_{slug or domain}",
            "kind": kind,
            "concept": store.ref(concept) if concept else None,
            "domain": domain or (concept["domain"] if concept else None),
            "title": title,
            "sentence": sentence,
            "numbers": numbers,
            "blocks": blocks if blocks is not None else (self.blocks(slug) if slug else []),
            "evidence": evidence if evidence is not None else (self.evidence(slug) if slug else []),
        }


def _shallow(ctx: _Context) -> list[dict]:
    """A core part of a subject never explored, although the subject has real volume."""
    out = []
    for slug, parent in sorted(
        ctx.concepts.items(), key=lambda p: (-len(ctx.applied(p[0])), -len(ctx.discussions(p[0])), p[0])
    ):
        talked, used = ctx.discussions(slug), ctx.applied(slug)
        if parent["domain"] == "mathematics" or len(ctx.days(slug)) < ENOUGH_DAYS:
            continue
        if len(talked) < ENOUGH_DISCUSSIONS and len(used) < ENOUGH_APPLIED:
            continue
        unexplored = [
            c
            for s, c in ctx.concepts.items()
            if c["parent_slug"] == slug
            and c["importance"] == "core"
            and c["status"] in UNSEEN
            and s not in ctx.basics
            and s not in ctx.implied
        ]
        if not unexplored:
            continue
        child = unexplored[0]
        if talked and used:
            lead = f"You've discussed {parent['name']} {_times(len(talked))} and have {_records(len(used))} of using it"
        elif used:
            lead = f"You have {_records(len(used))} of using {parent['name']}"
        else:
            lead = f"You've discussed {parent['name']} {_times(len(talked))}"
        out.append(
            ctx.gap(
                "shallow_area",
                child["slug"],
                f"{parent['name']}: a part is unexplored",
                f"{lead}. However, there's no recorded evidence that you've explored one part of it: "
                f"{child['name']}.",
                [
                    _number("Records that discuss it", len(talked), "conversations, reads and logs"),
                    _number("Records of practical use", len(used), "projects, experiments and recorded work"),
                ],
                evidence=ctx.evidence(slug),
            )
        )
    for domain in taxonomy.domains():
        mine = [s for s, c in ctx.concepts.items() if c["domain"] == domain["id"]]
        engaged = [s for s in mine if s not in ctx.basics and ctx.discussions(s)]
        records = set().union(*[ctx.discussions(s) for s in engaged])
        days = set().union(*[ctx.days(s) for s in engaged])
        if len(engaged) < ENOUGH_DISCUSSIONS or len(records) < ENOUGH_DISCUSSIONS or len(days) < ENOUGH_DAYS:
            continue
        if any(ctx.understood(s) or s in ctx.implied for s in mine):
            continue
        out.append(
            ctx.gap(
                "shallow_area",
                None,
                f"{domain['name']}: discussed but not shown",
                f"You've discussed {len(engaged)} concepts in {domain['name']} across {_records(len(records))}, "
                "with no recorded understanding or practical use of any of them.",
                [_number("Concepts discussed", len(engaged), f"of {len(mine)} in the domain")],
                domain=domain["id"],
                evidence=ctx.evidence(*engaged[:4]),
            )
        )
    return out[:6]


def _frequent(ctx: _Context) -> list[dict]:
    """Met often and the records show it is not understood."""
    picked = sorted(
        (ctx.concepts[s] for s in ctx.trouble if ctx.concepts[s]["mentions"] >= FREQUENT),
        key=lambda c: (-c["mentions"], c["slug"]),
    )[:6]
    return [
        ctx.gap(
            "frequent_not_understood",
            c["slug"],
            f"{c['name']}: often met, still unclear",
            f"You've come across {c['name']} {_times(c['mentions'])}, and "
            + (
                "your records show confusion or questions about it."
                if ctx.trouble[c["slug"]]
                else "you marked it as needing attention."
            )
            + " There is no newer evidence that you understand it.",
            [
                _number("Records that mention it", c["mentions"], "conversations, activities and reads"),
                _number(
                    "Signs of trouble",
                    len(ctx.trouble[c["slug"]]),
                    "misunderstandings, confusion or what-is-it questions",
                ),
            ],
        )
        for c in picked
    ]


def _under_trouble(ctx: _Context) -> tuple[list[dict], list[dict]]:
    """(used concepts whose fundamentals are not shown, missing foundations), from trouble only."""
    maths: dict[str, list[str]] = {}
    other: dict[str, list[str]] = {}
    used: dict[str, list[str]] = {}
    for slug in sorted(ctx.trouble):
        concept = ctx.concepts[slug]
        for needed in concept["prerequisites"]:
            if needed not in ctx.concepts or ctx.understood(needed):
                continue
            if needed in ctx.basics and needed not in ctx.trouble:
                continue  # school-level basics are never assumed missing
            if ctx.concepts[needed]["domain"] == "mathematics":
                maths.setdefault(needed, []).append(slug)
            elif concept["demonstrated"]:
                used.setdefault(slug, []).append(needed)
            else:
                other.setdefault(needed, []).append(slug)

    advanced = []
    for slug, needed in sorted(used.items(), key=lambda p: (-len(p[1]), p[0]))[:5]:
        concept = ctx.concepts[slug]
        missing = [ctx.concepts[s] for s in needed]
        advanced.append(
            ctx.gap(
                "advanced_without_fundamentals",
                slug,
                f"{concept['name']}: in use, fundamentals not shown",
                f"You've used {concept['name']} in practical work, and newer records show confusion or "
                f"questions about it. There is no recorded evidence that you understand {_names(missing)}.",
                [
                    _number(
                        "Prerequisites without evidence", len(missing), "nothing shows you understand them"
                    ),
                    _number("Prerequisites", len(concept["prerequisites"]), "from the concept map"),
                ],
                evidence=ctx.evidence(slug),
            )
        )

    missing_gaps = []
    for kind, label, table in (
        ("missing_math_foundation", "Maths foundation", maths),
        ("missing_prerequisite", "Missing prerequisite", other),
    ):
        for slug, users in sorted(table.items(), key=lambda p: (-len(p[1]), p[0]))[:6]:
            need = ctx.concepts[slug]
            above = [ctx.concepts[s] for s in users]
            missing_gaps.append(
                ctx.gap(
                    kind,
                    slug,
                    f"{label}: {need['name']}",
                    f"Your records show confusion or questions about {_names(above)}, which "
                    f"build{'s' if len(above) == 1 else ''} on {need['name']}. There is no recorded evidence "
                    f"that you understand {need['name']}.",
                    [
                        _number(
                            "Unclear concepts that build on it",
                            len(users),
                            "misunderstandings, confusion or what-is-it questions",
                        )
                    ],
                    blocks=[ctx.ref(s) for s in users[:4]] + ctx.project_refs({slug, *users}),
                    evidence=ctx.evidence(*users, slug),
                )
            )
    return advanced, missing_gaps


def _strong(ctx: _Context) -> list[dict]:
    out = []
    for domain in taxonomy.domains():
        mine = [c for c in ctx.concepts.values() if c["domain"] == domain["id"]]
        shown = sorted((c for c in mine if c["demonstrated"]), key=lambda c: -c["demonstrated"])
        if len(shown) >= 3:
            out.append(
                ctx.gap(
                    "strong_area",
                    None,
                    f"Strong area: {domain['name']}",
                    f"You have demonstrated evidence for {len(shown)} of {len(mine)} concepts in "
                    f"{domain['name']}, including {_names(shown)}.",
                    [
                        _number(
                            "Concepts with demonstrated evidence", len(shown), f"of {len(mine)} in the domain"
                        )
                    ],
                    domain=domain["id"],
                    evidence=ctx.evidence(*[c["slug"] for c in shown[:3]]),
                )
            )
    return out


def _stale(ctx: _Context) -> list[dict]:
    cutoff = clock.iso(clock.now() - timedelta(days=STALE_DAYS))
    if not any(r["at"] >= cutoff for rows in ctx.rows.values() for r in rows):
        return []  # nothing at all recorded lately, so silence about one topic says nothing
    in_recent_use = ctx.closure(
        s
        for s, rows in ctx.rows.items()
        if any(r["strength"] == "demonstrated" and r["at"] >= cutoff for r in rows)
    )
    old = sorted(
        (
            c
            for s, c in ctx.concepts.items()
            if s not in ctx.basics
            and s not in in_recent_use
            and c["last_seen_at"]
            and c["last_seen_at"] < cutoff
            and len(ctx.discussions(s) | ctx.applied(s)) >= 2
        ),
        key=lambda c: (-c["mentions"], c["last_seen_at"]),
    )[:6]
    out = []
    for c in old:
        last = store.day_of(ctx.conn, c["last_seen_at"])
        days = (date.fromisoformat(store.today(ctx.conn)) - date.fromisoformat(last)).days
        out.append(
            ctx.gap(
                "stale_topic",
                c["slug"],
                f"Nothing recorded lately: {c['name']}",
                f"Nothing recorded about {c['name']} for {days} days (last on {last}).",
                [_number("Days since the last record", days, "latest evidence date", "days")],
            )
        )
    return out


def _asking(ctx: _Context) -> list[dict]:
    asked: dict[str, list[str]] = {}
    for row in ctx.conn.execute(
        "SELECT f.concept_slug, f.conversation_id FROM findings f WHERE f.kind='question' "
        "AND f.status != 'rejected' AND f.concept_slug IS NOT NULL "
        f"AND f.conversation_id NOT IN {store.SUPERSEDED}"
    ):
        asked.setdefault(row[0], []).append(row[1])
    picked = sorted(
        ((s, v) for s, v in asked.items() if len(v) >= FREQUENT and s in ctx.concepts),
        key=lambda p: (-len(p[1]), p[0]),
    )[:5]
    out = []
    for slug, talks in picked:
        name, total, distinct = ctx.concepts[slug]["name"], len(talks), len(set(talks))
        out.append(
            ctx.gap(
                "repeated_asking",
                slug,
                f"Asked repeatedly: {name}",
                f"You've asked AI about {name} {_times(total)} across {distinct} "
                f"conversation{'' if distinct == 1 else 's'}.",
                [
                    _number("Questions", total, "question findings in imported conversations"),
                    _number("Conversations", distinct, "distinct imported conversations"),
                ],
            )
        )
    return out


def _industry(ctx: _Context) -> list[dict]:
    since = clock.iso(clock.now() - timedelta(days=INDUSTRY_DAYS))
    counts: Counter = Counter()
    for row in ctx.conn.execute(
        "SELECT concepts_json FROM developments WHERE status='active' AND event_at >= ?", (since,)
    ):
        counts.update(set(store.loads(row[0], [])))
    picked = [
        (s, n)
        for s, n in counts.most_common()
        if n >= 3
        and s in ctx.concepts
        and ctx.concepts[s]["status"] == "unexplored"
        and s not in ctx.basics
        and s not in ctx.implied
    ][:6]
    out = []
    for slug, number in picked:
        name = ctx.concepts[slug]["name"]
        ids = ctx.conn.execute(
            "SELECT d.id, d.title FROM developments d, json_each(d.concepts_json) j WHERE j.value=? "
            "AND d.status='active' ORDER BY d.event_at DESC LIMIT 3",
            (slug,),
        ).fetchall()
        out.append(
            ctx.gap(
                "industry_never_encountered",
                slug,
                f"In the industry, not in your record: {name}",
                f"{name} appears in {number} developments Richard collected in the last {INDUSTRY_DAYS} days. "
                "You have no recorded encounter with it.",
                [_number("Developments", number, f"collected in the last {INDUSTRY_DAYS} days")],
                evidence=[
                    {"type": "development", "id": r[0], "title": r[1], "route": f"/ai/d/{r[0]}"} for r in ids
                ],
            )
        )
    return out


def _mismatch(ctx: _Context) -> list[dict]:
    if ctx.conversations < THIN:
        return []  # with few imports, "no recorded study" only means little was imported
    studied = {
        r[0]
        for r in ctx.conn.execute(
            f"SELECT DISTINCT concept_slug FROM evidence WHERE kind IN ({','.join('?' * len(STUDY_KINDS))})",
            STUDY_KINDS,
        )
    }
    out = []
    for domain in taxonomy.domains():
        bare = [
            c
            for s, c in ctx.concepts.items()
            if c["domain"] == domain["id"] and c["demonstrated"] and s not in studied and s not in ctx.basics
        ]
        if len(bare) >= 2:
            out.append(
                ctx.gap(
                    "practice_theory_mismatch",
                    None,
                    f"{domain['name']}: practice without recorded study",
                    f"In {domain['name']} you have practical records for {len(bare)} concepts ({_names(bare)}) "
                    "with no recorded study or discussion of them.",
                    [_number("Concepts used but never studied", len(bare), "demonstrated evidence only")],
                    domain=domain["id"],
                    evidence=ctx.evidence(*[c["slug"] for c in bare[:3]]),
                )
            )
    return out


def _caveats(conversations: int) -> list[str]:
    if conversations >= THIN:
        return []
    return [
        (
            f"Based on {conversations} imported conversation{'' if conversations == 1 else 's'}. That is "
            "little to go on: something missing from your record may simply not have been imported."
        )
    ]


def gaps(conn: sqlite3.Connection) -> list[dict]:
    ctx = _Context(conn)
    advanced, missing = _under_trouble(ctx)
    out, named = [], set()
    # One gap per concept among these, the most informative first.
    for gap in [*_shallow(ctx), *advanced, *_frequent(ctx), *missing]:
        slug = gap["concept"]["slug"] if gap["concept"] else None
        if slug is None or slug not in named:
            named.add(slug)
            out.append(gap)
    for rule in (_asking, _industry, _stale, _mismatch, _strong):
        out += rule(ctx)
    caveats = _caveats(ctx.conversations)
    return [{**gap, "caveats": caveats} for gap in out]
