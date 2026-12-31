"""Papers, capabilities and claims derived from developments. Unknown stays null."""

import json
import re
import sqlite3

from server import clock, search, taxonomy
from server.ids import new_id
from server.intel import capability, classify
from server.intel.textutil import clean, content_hash, sentences, title_tokens

PROPOSED = re.compile(
    r"\b(we|this (paper|work)) (also )?(propose|introduce|present|develop|release)s?\b", re.IGNORECASE
)
FOUND = re.compile(
    r"\b(we (show|find|demonstrate|observe)|results (show|demonstrate|indicate)|achiev(e|es|ed|ing)|"
    r"outperform\w*|improv(es|ed|ing)|reduc(es|ed|ing))\b",
    re.IGNORECASE,
)
MEASURED = re.compile(
    r"\d+(\.\d+)?\s*(%|x\b|×|points)|\b\d+ (benchmarks|datasets|tasks|models)\b|experiments on"
)
LIMITED = re.compile(
    r"\b(limitation|however|does not|fails? to|remains? (a )?(challenge|open)|only when)\b", re.IGNORECASE
)
GITHUB_LINK = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+")
HUB_LINK = re.compile(r"https://huggingface\.co/(?!papers/|datasets/|spaces/)[\w.-]+/[\w.-]+")


def extract_report(abstract: str | None) -> dict:
    """Quote the sentences that state what is proposed, found and measured (SPEC §2.3)."""
    found = sentences(abstract)

    def pick(pattern: re.Pattern, skip: set[str]) -> str | None:
        return next((s for s in found if pattern.search(s) and s not in skip), None)

    proposed = pick(PROPOSED, set())
    main = pick(FOUND, {proposed})
    measured = pick(MEASURED, {proposed, main})
    limits = pick(LIMITED, {proposed, main, measured})
    filled = any((proposed, main, measured, limits))
    return {
        "what_changed": proposed,
        "main_finding": main,
        "evidence": measured,
        "limitations": limits,
        "significance": None,
        "method": "abstract_extract" if filled else None,
    }


def upsert_paper(
    conn: sqlite3.Connection, dev: sqlite3.Row, items: list[dict], labs: list[str]
) -> str | None:
    papers = [i for i in items if i["item_type"] == "paper" or i["arxiv_id"]]
    if not papers:
        return None
    lead = max(papers, key=lambda i: (i["item_type"] == "paper", len(i["summary"] or "")))
    identifier = lead["arxiv_id"] or (lead["native_id"] if lead["item_type"] == "paper" else None)
    row = None
    if identifier:
        row = conn.execute("SELECT * FROM papers WHERE arxiv_id=?", (identifier,)).fetchone()
    if row is None:
        row = conn.execute("SELECT * FROM papers WHERE development_id=?", (dev["id"],)).fetchone()
    if row is None and lead["item_type"] != "paper":
        return None
    abstract = max((i["summary"] or "" for i in papers if i["item_type"] == "paper"), key=len, default="")
    abstract = abstract or (row["abstract"] if row else None)
    links = f"{abstract or ''}"
    code_url = next((i["raw"].get("code_url") for i in items if i["raw"].get("code_url")), None)
    github = GITHUB_LINK.search(links)
    code_url = code_url or (github[0].rstrip(".") if github else (row["code_url"] if row else None))
    hub = HUB_LINK.search(links)
    weights_url = hub[0].rstrip(".") if hub else (row["weights_url"] if row else None)
    authors = next((i["raw"]["authors"] for i in papers if i["raw"].get("authors")), None)
    title = lead["title"] if lead["item_type"] == "paper" else row["title"]
    trending = json.loads(row["trending_json"]) if row else {}
    for item in items:
        engagement = item["engagement"]
        for source, target in (("hf_upvotes", "hf_upvotes"), ("hn_points", "hn_points")):
            if engagement.get(source) is not None:
                trending[target] = max(engagement[source], trending.get(target) or 0)
    trending["discussions"] = sum(1 for i in items if i["platform"] in classify.SOCIAL_PLATFORMS)
    now = clock.now_iso()
    values = {
        "arxiv_id": identifier,
        "title": title,
        "authors_json": json.dumps(authors or (json.loads(row["authors_json"]) if row else [])),
        "labs_json": json.dumps(labs or (json.loads(row["labs_json"]) if row else [])),
        "abstract": abstract or None,
        "published_at": lead["published_at"] or (row["published_at"] if row else None),
        "url": f"https://arxiv.org/abs/{identifier}" if identifier else dev["primary_url"],
        "pdf_url": f"https://arxiv.org/pdf/{identifier}" if identifier else None,
        "code_url": code_url,
        "weights_url": weights_url,
        "tags_json": json.dumps(classify.paper_tags(title, abstract, code_url, weights_url)),
        "concepts_json": json.dumps(taxonomy.match(f"{title}. {abstract or ''}")[:12]),
        "trending_json": json.dumps(trending),
        "report_json": json.dumps(
            extract_report(abstract)
            if not row or json.loads(row["report_json"]).get("method") != "owner"
            else json.loads(row["report_json"])
        ),
        "development_id": dev["id"],
    }
    if row is None:
        paper_id = new_id("ppr")
        conn.execute(
            f"INSERT INTO papers(id, created_at, updated_at, {', '.join(values)}) "
            f"VALUES (?,?,?,{','.join('?' * len(values))})",
            (paper_id, now, now, *values.values()),
        )
    else:
        paper_id = row["id"]
        if any(values[k] != row[k] for k in values):
            conn.execute(
                f"UPDATE papers SET {', '.join(k + '=?' for k in values)}, updated_at=? WHERE id=?",
                (*values.values(), now, paper_id),
            )
    search.upsert(
        conn,
        "paper",
        paper_id,
        title,
        abstract,
        json.loads(values["tags_json"]),
        clock.day_of(values["published_at"], clock.tz(conn)),
        search.route_for("paper", paper_id),
    )
    return paper_id


CREDIBILITY = {
    "independent_test": ("high", "A separate party reports testing it under stated conditions."),
    "author_report": ("medium", "Only the author or developer reports it so far."),
    "demo_only": ("low", "Only a demonstration without a stated method."),
    "unverified": ("low", "No author source or independent test is linked."),
    "disputed": ("low", "Someone reports that it could not be reproduced or is disputed."),
    "rumour": ("low", "It is a rumour or leak."),
}


def claim_categories(subkinds: list[str]) -> list[str]:
    """The claimed categories follow the "capability_claim" marker."""
    if "capability_claim" not in subkinds:
        return []
    after = subkinds[subkinds.index("capability_claim") + 1 :]
    return [name for name in after if name in capability.CATEGORIES]


def discovered_by(title: str, category: str, items: list[dict], official: str | None) -> str | None:
    """Only what the sources say: "How <name> used ...", the channel's owner, the paper's authors,
    or "by <company>"."""
    user = re.match(r"How (?!we\b)([A-Z][\w&-]*(?: [A-Z][\w&-]*)?) (used|uses) ", title)
    if user and not capability.MODEL_MENTION.search(user[1]):
        return user[1]  # a customer story: the publisher is not who did it
    if official:
        return official
    paper = next((i for i in items if i["item_type"] == "paper" and i["author"]), None)
    if paper:
        return paper["author"]
    if category in ("failure_case", "unexpected_behaviour"):
        return None  # the company named is the subject of the report, not its author
    named = re.search(r"\bby (OpenAI|Anthropic|Google DeepMind|DeepMind|Meta|NVIDIA|DeepSeek|Mistral|xAI)\b|"
                      r"^(OpenAI|Anthropic|Google DeepMind|DeepMind|Meta|NVIDIA|DeepSeek|Mistral|xAI)(:|'s| )",
                      title)  # fmt: skip
    return (named[1] or named[2]) if named else None


def what_happened(title: str, summaries: list[str | None]) -> str | None:
    """A source's own sentence that says more than the headline does, else None.

    "More" is three new words or longer text than a category label or a bare link.
    """
    known = title_tokens(title)
    for summary in summaries:
        for sentence in sentences(summary)[:3]:
            words = title_tokens(re.sub(r"https?://\S+", " ", sentence))
            if len(sentence.split()) >= 6 and len(words - known) >= 3:
                return clean(sentence, 300)
    return None


def upsert_capability(
    conn: sqlite3.Connection, dev: sqlite3.Row, items: list[dict], models: list[str], official: str | None
) -> None:
    """One record per development that claims a capability (SPEC §2.2). Unknown stays unknown."""
    row = conn.execute("SELECT * FROM capabilities WHERE development_id=?", (dev["id"],)).fetchone()
    subkinds = json.loads(dev["subkinds_json"])
    claimed = claim_categories(subkinds)
    if dev["status"] != "active" or not (claimed or dev["kind"] == "capability"):
        if row and not row["owner_edited"]:
            conn.execute("DELETE FROM capabilities WHERE id=?", (row["id"],))
            search.delete(conn, "capability", row["id"])
        return
    if row and row["owner_edited"]:
        return
    category = claimed[0] if claimed else "new_capability"
    reproductions = [
        {"url": i["url"], "note": f"{i['role']}: {i['title'][:160]}"}
        for i in items
        if i["role"] in ("replication", "disagreement")
    ]
    replicated = any(i["role"] == "replication" and i["independent"] for i in items)
    disputed = any(i["role"] == "disagreement" for i in items)
    reproduced = (
        "partial" if replicated and disputed else "yes" if replicated else "no" if disputed else "unknown"
    )
    # A claim counts as a demonstration until someone else reproduces or disputes it.
    evidence = (
        dev["evidence"] if dev["evidence"] in ("independent_test", "disputed", "rumour") else "demo_only"
    )
    level, reason = CREDIBILITY[evidence]
    text = f"{dev['title']}. {dev['summary'] or ''}"
    found = sentences(dev["summary"])
    in_title = next((m for m in models if m.lower() in dev["title"].lower()), None)
    now = clock.now_iso()
    values = {
        "title": dev["title"],
        "category": category,
        "demo_url": dev["primary_url"],
        "model": in_title or capability.model_in(dev["title"], dev["summary"]),
        "discovered_by": discovered_by(dev["title"], category, items, official),
        "discovered_at": dev["published_at"],
        "what_happened": what_happened(dev["title"], [dev["summary"], *(i["summary"] for i in items)]),
        "conditions": next((s for s in found if classify.CONDITIONS.search(s)), None),
        "reproduced": reproduced,
        "reproductions_json": json.dumps(reproductions),
        "previous_models": "no" if capability.NOT_BEFORE.search(text) else "unknown",
        "limitations": next((s for s in found if LIMITED.search(s)), None),
        "credibility": level,
        "credibility_reason": reason,
        "evidence": evidence,
    }
    if row is None:
        cap_id = new_id("cap")
        conn.execute(
            f"INSERT INTO capabilities(id, development_id, created_at, updated_at, {', '.join(values)}) "
            f"VALUES (?,?,?,?,{','.join('?' * len(values))})",
            (cap_id, dev["id"], now, now, *values.values()),
        )
    else:
        cap_id = row["id"]
        if any(values[k] != row[k] for k in values):
            conn.execute(
                f"UPDATE capabilities SET {', '.join(k + '=?' for k in values)}, updated_at=? WHERE id=?",
                (*values.values(), now, cap_id),
            )
    index_capability(conn, cap_id)


def index_capability(conn: sqlite3.Connection, cap_id: str) -> None:
    row = conn.execute("SELECT * FROM capabilities WHERE id=?", (cap_id,)).fetchone()
    search.upsert(
        conn,
        "capability",
        cap_id,
        row["title"],
        row["what_happened"],
        [row["category"], row["model"] or ""],
        clock.day_of(row["discovered_at"], clock.tz(conn)),
        search.route_for("capability", cap_id),
    )


ASSERTION = re.compile(
    r"\b(achiev\w+|outperform\w*|improv\w+|reduc\w+|reach\w+|releas\w+|introduc\w+|support\w+|solv\w+|"
    r"is (now )?available|\d+(\.\d+)?\s*(%|x\b|×))",
    re.IGNORECASE,
)
HARDWARE_WORDS = re.compile(r"\b([HBL]\d{2,3}|MI\d{3}X?|RTX ?\d{4}|TPU|Blackwell|Rubin)\b")


def claims_for(dev_id: str, items: list[dict], evidence: str) -> list[dict]:
    """One narrow claim from the primary source, with what it does not say listed as unknown."""
    if not items:
        return []
    primary = next((i for i in items if i["role"] == "origin"), items[0])
    text = primary["summary"] or ""
    candidates = [s for s in sentences(text) if ASSERTION.search(s)]
    # A sentence with a number states something checkable; prefer it.
    assertion = next((s for s in candidates if re.search(r"\d+(\.\d+)?\s*(%|x\b|×)", s)), None)
    assertion = assertion or (candidates[0] if candidates else primary["title"])
    both = f"{primary['title']}. {text}"
    conditions = []
    gpus = classify.gpus_in(both) or list(dict.fromkeys(HARDWARE_WORDS.findall(both)))[:4]
    if gpus:
        conditions.append("Hardware mentioned: " + ", ".join(g if isinstance(g, str) else g[0] for g in gpus))
    engines = classify.engines_in(both)
    if engines:
        conditions.append("Software mentioned: " + ", ".join(engines))
    benchmark = classify.BENCHMARK.search(both)
    if benchmark:
        conditions.append(f"Benchmark mentioned: {benchmark[0]}")
    unknowns = []
    if not gpus:
        unknowns.append("Hardware is not stated.")
    if re.search(r"\d\s*(x\b|×|%)|faster|better|cheaper", assertion, re.IGNORECASE) and not re.search(
        r"\b(than|over|versus|vs\.?|compared|baseline|from)\b", assertion, re.IGNORECASE
    ):
        unknowns.append("The comparison baseline is not stated.")
    if not any(i["role"] == "replication" for i in items):
        unknowns.append("No independent reproduction is linked.")
    counter = next((i["title"] for i in items if i["role"] == "disagreement"), None)
    return [
        {
            "id": "clm_" + content_hash(dev_id, primary["id"])[:20],
            "assertion": assertion[:400],
            "conditions": conditions,
            "scope": None,
            "evidence": evidence,
            "source_item_id": primary["id"],
            "counterevidence": counter,
            "unknowns": unknowns,
        }
    ]


def store_claims(conn: sqlite3.Connection, dev_id: str, items: list[dict], evidence: str) -> None:
    conn.execute("DELETE FROM claims WHERE development_id=?", (dev_id,))
    for claim in claims_for(dev_id, items, evidence):
        conn.execute(
            "INSERT INTO claims(id, development_id, assertion, conditions_json, scope, evidence, "
            "source_item_id, counterevidence, unknowns_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                claim["id"],
                dev_id,
                claim["assertion"],
                json.dumps(claim["conditions"]),
                claim["scope"],
                claim["evidence"],
                claim["source_item_id"],
                claim["counterevidence"],
                json.dumps(claim["unknowns"]),
                clock.now_iso(),
            ),
        )
