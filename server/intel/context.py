"""Lookups shared by one ingest or ranking run: settings, profile, companies, models."""

import json
import logging
import re
import sqlite3

from server import clock, settings_store
from server.intel import modelsdb, registry, technologies
from server.intel.textutil import word_pattern

logger = logging.getLogger(__name__)


def build_profile(conn: sqlite3.Connection, settings: dict | None = None) -> dict:
    """Worker C's interest profile plus what the owner set in Settings."""
    settings = settings or settings_store.stored(conn)
    profile: dict = {}
    try:
        from server.personal.profile import interest_profile

        profile = dict(interest_profile(conn))
    except Exception as error:  # noqa: BLE001 — ranking still works from settings alone
        logger.warning("Interest profile unavailable: %s", type(error).__name__)

    def union(key: str, extra: list) -> None:
        have = list(profile.get(key) or [])
        profile[key] = have + [v for v in extra if v not in have]

    union("followed_topics", settings["followed_topics"])
    union("used_models", settings["used_models"])
    union("used_providers", settings["used_providers"])
    union("watched_companies", [r[0] for r in conn.execute("SELECT id FROM companies WHERE watched=1")])
    profile["interests"] = settings["interests"]
    profile["startup_focus"] = [*settings["startup"]["focus"]]
    return profile


class Companies:
    def __init__(self, conn: sqlite3.Connection):
        self.names: dict[str, str] = {}
        self.orgs: dict[str, str] = dict(registry.ORG_SLUGS)
        self.patterns: list[tuple[str, re.Pattern | None, list[re.Pattern]]] = []
        for row in conn.execute("SELECT id, name, aliases_json, github_org, hf_org FROM companies"):
            self.names[row["id"]] = row["name"]
            for org in (row["github_org"], row["hf_org"]):
                if org:
                    self.orgs.setdefault(org.lower(), row["id"])
            aliases = json.loads(row["aliases_json"]) or [row["name"]]
            exact = [
                re.compile(rf"(?<![\w-]){re.escape(a[1:])}(?![\w-])") for a in aliases if a.startswith("=")
            ]
            loose = [a for a in aliases if not a.startswith("=")]
            self.patterns.append((row["id"], word_pattern(loose) if loose else None, exact))

    def find(self, text: str) -> list[str]:
        out = []
        for company_id, loose, exact in self.patterns:
            if (loose and loose.search(text)) or any(p.search(text) for p in exact):
                out.append(company_id)
        return out


class Context:
    def __init__(self, conn: sqlite3.Connection):
        self.settings = settings_store.stored(conn)
        self.weights = self.settings["ranking_weights"]
        self.profile = build_profile(conn, self.settings)
        self.companies = Companies(conn)
        self.models = modelsdb.Names(conn)
        self.technologies = technologies.Matcher(conn)
        self.now = clock.now()
        self.watchlists = [
            {
                "companies": set(json.loads(r["companies_json"])),
                "topics": set(json.loads(r["topics_json"])),
                "models": set(json.loads(r["models_json"])),
                "notify": json.loads(r["notify_json"]),
            }
            for r in conn.execute("SELECT * FROM watchlists")
        ]
