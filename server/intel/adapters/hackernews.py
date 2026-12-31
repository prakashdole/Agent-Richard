"""Hacker News through the public Algolia search API.

Two reads: popular AI stories of the last few days, and title searches for claimed capabilities
and failures over the last month (SPEC §2.2), keeping only stories that actually claim one.
"""

import re
from datetime import timedelta
from urllib.parse import urlencode

from server import clock
from server.intel import capability, classify
from server.intel.adapters import Batch, Context, Item, require_json
from server.intel.textutil import clean
from server.intel.urls import safe_canonical

API = "https://hn.algolia.com/api/v1/search_by_date"
RANKED = "https://hn.algolia.com/api/v1/search"
CAPABILITY_QUERIES = (
    "conjecture", "theorem", "Erdős", "solves", "disproves", "reconstruct", "breakthrough", "discovered",
    "autonomously", "for the first time", "first AI", "superhuman", "outperforms", "lip reading",
    "hours agent", "sabotage", "rogue agent", "deceive", "cheated", "escaped", "jailbreak", "fails",
    "cannot", "keeps breaking", "vulnerabilities found",
)  # fmt: skip
AI_TITLE = re.compile(
    r"\b(AI|A\.I\.|AGI|LLMs?|GPTs?|ChatGPT|Claude|Gemini|Llama|Qwen|DeepSeek|Mistral|Kimi|GLM|Grok|OpenAI|"
    r"Anthropic|DeepMind|Hugging ?Face|NVIDIA|CUDA|GPUs?|TPUs?|transformers?|diffusion|inference|"
    r"neural (net|network)s?|machine learning|deep learning|language models?|agents?|agentic|MCP|vLLM|SGLang|"
    r"llama\.cpp|ollama|embeddings?|RAG|fine[- ]?tun\w+|quanti[sz]\w+|reasoning model|copilot|codex|arXiv)\b",
    re.IGNORECASE,
)


def parse_hits(payload: dict, *, require_ai: bool = True) -> list[Item]:
    items = []
    for hit in payload.get("hits") or []:
        identifier = str(hit.get("objectID", ""))
        title = clean(hit.get("title"), 300)
        text = f"{title} {hit.get('url') or ''}"
        if not identifier.isdigit() or not title or (require_ai and not AI_TITLE.search(text)):
            continue
        published = clock.parse(hit.get("created_at"))
        items.append(
            Item(
                native_id=identifier,
                url=f"https://news.ycombinator.com/item?id={identifier}",
                title=title,
                summary=clean(hit.get("story_text"), 600) or None,
                author=clean(hit.get("author"), 80) or None,
                published_at=clock.iso(published) if published else None,
                platform="hackernews",
                item_type="post",
                engagement={"hn_points": hit.get("points"), "comments": hit.get("num_comments")},
                raw={"target": safe_canonical(hit.get("url"))},
            )
        )
    return items


def fetch(ctx: Context) -> Batch:
    since = int((ctx.now - timedelta(days=ctx.config.get("days", 3))).timestamp())
    points = int(ctx.config.get("points", 80))
    url = f"{API}?tags=story&numericFilters=points%3E{points},created_at_i%3E{since}&hitsPerPage=200"
    return Batch(items=parse_hits(require_json(ctx.get(url, max_bytes=4_000_000, timeout=20))))


def claiming(items: list[Item]) -> list[Item]:
    """Only stories whose title claims a feat or a failure by an AI system."""
    return [
        item
        for item in items
        if capability.claims(
            item.title,
            item.summary,
            item_type=item.item_type,
            lab_link=classify.is_lab_link(item.raw.get("target") or ""),
        )
    ]


def fetch_capabilities(ctx: Context) -> Batch:
    since = int((ctx.now - timedelta(days=ctx.config.get("days", 30))).timestamp())
    points = int(ctx.config.get("points", 20))
    found: dict[str, Item] = {}
    for query in ctx.config.get("queries", CAPABILITY_QUERIES)[:30]:
        params = urlencode(
            {
                "query": query,
                "tags": "story",
                "restrictSearchableAttributes": "title",
                "numericFilters": f"points>{points},created_at_i>{since}",
                "hitsPerPage": 40,
            }
        )
        payload = require_json(ctx.get(f"{RANKED}?{params}", max_bytes=2_000_000, timeout=20))
        for item in claiming(parse_hits(payload, require_ai=False)):
            found.setdefault(item.native_id, item)
    return Batch(items=list(found.values()))
