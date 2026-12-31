"""GitHub REST API: releases, tracked-repo snapshots, new repositories. A token is optional."""

import re
from datetime import timedelta
from urllib.parse import quote

from server import clock, config
from server.intel.adapters import Batch, Context, Item, require_json
from server.intel.textutil import clean

API = "https://api.github.com"
HIGHLIGHT = re.compile(
    r"kernel|kv[- ]?cache|kv[- ]?transfer|quanti[sz]|\bfp[48]\b|nvfp4|\bint[48]\b|awq|gptq|speculative|"
    r"eagle[- ]?[0-9]?|medusa|dflash|tensor[- ]parallel|pipeline[- ]parallel|expert[- ]parallel|"
    r"data[- ]parallel|disaggregat|flashattention|flash attention|\bcuda\b|\brocm\b|\btpu\b|"
    r"\b[hbl]\d{2,3}\b|blackwell|\brubin\b|mi\d{3}x?|hopper|\bmoe\b|new model|model support|"
    r"support for [A-Z]|throughput|latency|prefill|decod(e|ing)|batching",
    re.IGNORECASE,
)
AI_TOPIC = re.compile(
    r"\b(ai|llm|llms|agent|agents|agentic|mcp|model|models|inference|transformer|diffusion|rag|gpt|"
    r"machine[- ]learning|deep[- ]learning|neural|vision|speech|embedding)\b",
    re.IGNORECASE,
)


def headers() -> dict[str, str]:
    out = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = config.env("RICHARD_GITHUB_TOKEN")
    if token:
        out["Authorization"] = f"Bearer {token}"
    return out


def highlights(body: str | None, limit: int = 12) -> list[str]:
    """Release-note lines about kernels, KV cache, quantisation, speculation, parallelism or hardware."""
    out: list[str] = []
    for line in (body or "").splitlines():
        line = re.sub(r"^\s*(?:[-*+]|\d+\.|#+)\s*", "", line.strip())
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"\s+by @[\w-]+ in (#\d+|https?://\S+)$", "", line)
        line = clean(line.replace("**", "").replace("`", ""), 220)
        if len(line) > 12 and HIGHLIGHT.search(line) and line not in out:
            out.append(line)
        if len(out) >= limit:
            break
    return out


def parse_releases(
    payload: list, repo: str, *, now, max_age_days: int = 21, only_highlighted: bool = False
) -> Batch:
    batch = Batch()
    name = repo.split("/", 1)[1]
    for row in payload:
        tag = clean(row.get("tag_name"), 80)
        url = row.get("html_url") or ""
        if row.get("draft") or not tag or not url.startswith(f"https://github.com/{repo}/releases/"):
            continue
        published = clock.parse(row.get("published_at"))
        notes = highlights(row.get("body"))
        record = {
            "repo_id": repo,
            "tag": tag,
            "name": clean(row.get("name"), 200) or None,
            "published_at": clock.iso(published) if published else None,
            "url": url,
            "highlights": notes,
        }
        batch.releases.append(record)
        if published and published < now - timedelta(days=max_age_days):
            continue
        if only_highlighted and not notes:
            continue
        batch.items.append(
            Item(
                native_id=f"{repo}@{tag}",
                url=url,
                title=f"{name} {tag} released",
                summary=clean("; ".join(notes) if notes else row.get("body"), 900) or None,
                author=repo.split("/", 1)[0],
                published_at=record["published_at"],
                platform="github",
                item_type="release",
                raw={
                    "repo": repo,
                    "tag": tag,
                    "highlights": notes,
                    "prerelease": bool(row.get("prerelease")),
                },
            )
        )
    return batch


def repo_record(row: dict) -> dict | None:
    full_name = row.get("full_name", "")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", full_name) or row.get("private"):
        return None
    return {
        "id": full_name,
        "url": f"https://github.com/{full_name}",
        "description": clean(row.get("description"), 400) or None,
        "stars": row.get("stargazers_count"),
        "forks": row.get("forks_count"),
        "language": row.get("language"),
        "topics": [t for t in row.get("topics") or [] if isinstance(t, str)][:20],
        "created_at": row.get("created_at"),
        "pushed_at": row.get("pushed_at"),
        "archived": bool(row.get("archived")),
        "fork": bool(row.get("fork")),
    }


def repo_item(record: dict) -> Item:
    owner, _ = record["id"].split("/", 1)
    title = f"{record['id']}: {record['description']}" if record["description"] else record["id"]
    return Item(
        native_id=record["id"],
        url=record["url"],
        title=clean(title, 280),
        summary=record["description"],
        author=owner,
        published_at=record["created_at"],
        platform="github",
        item_type="repo",
        engagement={"stars": record["stars"], "forks": record["forks"]},
        raw={"repo": record["id"], "topics": record["topics"], "language": record["language"]},
    )


def parse_search(payload: dict, *, min_item_stars: int | None, require_ai: bool = False) -> Batch:
    batch = Batch()
    for row in payload.get("items") or []:
        record = repo_record(row)
        if not record:
            continue
        text = f"{record['description'] or ''} {' '.join(record['topics'])}"
        if require_ai and not AI_TOPIC.search(text):
            continue
        batch.repos.append(record)
        if min_item_stars is not None and (record["stars"] or 0) >= min_item_stars:
            batch.items.append(repo_item(record))
    return batch


def _search(ctx: Context, query: str, per_page: int) -> dict:
    url = f"{API}/search/repositories?q={quote(query)}&sort=stars&order=desc&per_page={per_page}"
    return require_json(ctx.get(url, headers=headers(), max_bytes=4_000_000, timeout=20))


def fetch_releases(ctx: Context) -> Batch:
    repo = ctx.config["repo"]
    result = ctx.get(f"{API}/repos/{repo}/releases?per_page=10", headers=headers(), max_bytes=4_000_000)
    return parse_releases(
        require_json(result, list),
        repo,
        now=ctx.now,
        only_highlighted=ctx.config.get("only_highlighted", False),
    )


def fetch_tracked(ctx: Context) -> Batch:
    """Stars, pushes and archive state of tracked repositories in one search request."""
    repos = ctx.config.get("repos", [])[:40]
    if not repos:
        return Batch()
    payload = _search(ctx, " ".join(f"repo:{r}" for r in repos) + " fork:true", 50)
    return parse_search(payload, min_item_stars=None)


def fetch_new(ctx: Context) -> Batch:
    since = (ctx.now - timedelta(days=30)).date().isoformat()
    batch, seen = Batch(), set()
    for topic in ctx.config.get("topics", ["llm"])[:6]:
        found = parse_search(_search(ctx, f"topic:{topic} created:>{since}", 20), min_item_stars=150)
        batch.items += [i for i in found.items if i.native_id not in seen]
        for record in found.repos:
            if record["id"] not in seen:
                seen.add(record["id"])
                batch.repos.append(record)
    return batch


def fetch_org_repos(ctx: Context) -> Batch:
    orgs = [o for o in ctx.config.get("orgs", []) if re.fullmatch(r"[\w-]+", o)][:20]
    if not orgs:
        return Batch()
    since = (ctx.now - timedelta(days=30)).date().isoformat()
    query = " ".join(f"org:{o}" for o in orgs) + f" created:>{since}"
    return parse_search(_search(ctx, query, 40), min_item_stars=200, require_ai=True)
