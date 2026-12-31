"""Shared concept taxonomy and the deterministic alias matcher.

Matching rules (see docs/analysis-rules.md):
- text and aliases are split into word tokens, so hyphens, dots and slashes never matter;
- an alias only matches whole tokens, never inside a word, and never across sentence punctuation;
- the longest alias wins ("vector database" is not also "vector");
- an alias written "=MoE" matches only with that exact capitalisation;
- plurals of the last word match too;
- a concept's `not` phrases ("pay attention") suppress matches inside them.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "taxonomy.json"
TOKEN = re.compile(r"[A-Za-z0-9]+(?:\+\+|#)?")
BARRIER = re.compile(r"[.!?;:](?=\s|$)|\n|[,()\[\]{}|]")


def _tokens(phrase: str) -> list[str]:
    return TOKEN.findall(phrase)


def _plural(word: str) -> str | None:
    lower = word.lower()
    if len(word) < 3 or not word.isalpha():
        return None
    if lower.endswith(("ss", "ch", "sh", "x")):
        return word + "es"
    if lower.endswith("s"):
        return None
    if lower.endswith("y") and lower[-2] not in "aeiou":
        return word[:-1] + "ies"
    return word + "s"


class Matcher:
    def __init__(self, concepts: Iterable[dict]) -> None:
        self.table: dict[tuple[str, ...], list[tuple[str, tuple[str, ...] | None]]] = {}
        self.exclude: dict[str, list[list[str]]] = {}
        self.domains: dict[str, str] = {}
        self.basics: set[str] = set()  # core maths and engineering: never "new" from a passing aside
        for concept in concepts:
            self.domains[concept["slug"]] = concept.get("domain", "")
            if concept.get("importance") == "core" and concept.get("domain") in (
                "mathematics",
                "engineering",
            ):
                self.basics.add(concept["slug"])
            aliases = list(concept.get("aliases") or [])
            if not concept.get("noname"):
                aliases.append(concept["name"])
            for alias in aliases:
                self._add(concept["slug"], alias)
            if concept.get("not"):
                self.exclude[concept["slug"]] = [[t.lower() for t in _tokens(p)] for p in concept["not"]]
        self.longest = max((len(key) for key in self.table), default=1)

    def _add(self, slug: str, alias: str) -> None:
        exact = alias.startswith("=")
        words = _tokens(alias.lstrip("="))
        if not words:
            return
        forms = [words]
        plural = _plural(words[-1])
        if plural:
            forms.append([*words[:-1], plural])
        for form in forms:
            key = tuple(w.lower() for w in form)
            entry = (slug, tuple(form) if exact else None)
            bucket = self.table.setdefault(key, [])
            if entry not in bucket:
                bucket.append(entry)

    def _excluded(self, slug: str, lower: list[str], start: int, end: int) -> bool:
        for phrase in self.exclude.get(slug, []):
            size = len(phrase)
            for at in range(max(0, end - size), start + 1):
                if lower[at : at + size] == phrase:
                    return True
        return False

    def locate(self, text: str) -> list[tuple[str, int, int]]:
        """Every match as (slug, start, end) character offsets, in order, with repeats."""
        text = text or ""
        found: list[tuple[str, int, int]] = []
        cursor = 0
        for barrier in [*BARRIER.finditer(text), None]:
            stop = barrier.start() if barrier else len(text)
            offset, segment = cursor, text[cursor:stop]
            cursor = barrier.end() if barrier else stop
            tokens = list(TOKEN.finditer(segment))
            words = [t.group() for t in tokens]
            lower = [w.lower() for w in words]
            i = 0
            while i < len(words):
                step = 1
                for size in range(min(self.longest, len(words) - i), 0, -1):
                    entries = self.table.get(tuple(lower[i : i + size]))
                    if not entries:
                        continue
                    hits = [
                        slug
                        for slug, exact in entries
                        if (exact is None or exact == tuple(words[i : i + size]))
                        and not self._excluded(slug, lower, i, i + size)
                    ]
                    if hits:
                        span = (offset + tokens[i].start(), offset + tokens[i + size - 1].end())
                        found.extend((slug, *span) for slug in dict.fromkeys(hits))
                        step = size
                        break
                i += step
        return found

    def find(self, text: str) -> list[str]:
        """Every match in order, with repeats (used for counting)."""
        return [slug for slug, _, _ in self.locate(text)]

    def match(self, text: str) -> list[str]:
        """Unique slugs in order of first mention."""
        return list(dict.fromkeys(self.find(text)))


@lru_cache(maxsize=1)
def raw() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def matcher() -> Matcher:
    return Matcher(raw()["concepts"])


@lru_cache(maxsize=1)
def _by_slug() -> dict[str, dict]:
    return {c["slug"]: c for c in concepts()}


def domains() -> list[dict]:
    """The 14 knowledge domains as {id, name}."""
    return [dict(d) for d in raw()["domains"]]


def concepts() -> list[dict]:
    """Every concept: slug, name, domain, parent, aliases, prerequisites, importance, description."""
    return [
        {
            "slug": c["slug"],
            "name": c["name"],
            "domain": c["domain"],
            "parent": c.get("parent"),
            "aliases": [a.lstrip("=") for a in c.get("aliases", [])],
            "prerequisites": list(c.get("prerequisites", [])),
            "importance": c.get("importance", "useful"),
            "in_curriculum": bool(c.get("curriculum")),
            "basic": bool(c.get("basic")),  # school-level: never reported as a gap from missing records
            "description": c.get("description"),
        }
        for c in raw()["concepts"]
    ]


def match(text: str) -> list[str]:
    """Concept slugs mentioned in `text` (deterministic, word-boundary alias matching)."""
    return matcher().match(text)


def domain_of(slug: str) -> str:
    """Domain id of a concept, or "" when unknown."""
    concept = _by_slug().get(slug)
    return concept["domain"] if concept else ""
