"""Fictional, clearly labelled personal record for the sample workspace.

Everything here is invented: the models ("Nimbus"), the numbers, the links and the chats.
It goes through the same import and record functions the owner uses, so every derived view
and gap rule shows what it would really do.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from server import clock, settings_store
from server.personal import activities, experiments, importer, knowledge, library, projects

TAG = " (sample)"


def _chats() -> list[tuple[int, str, str, list[tuple[str, str]]]]:
    """(days ago, origin, title, messages)."""
    transfer = (
        "Compare speculative decoding with continuous batching for a small team that serves one large model "
        "on a single card and cares most about time to first token"
    )
    long_answer = (
        "For one card, continuous batching is the first thing to enable, because it raises total throughput "
        "without changing the output. Speculative decoding helps a single request decode faster when the "
        "drafter agrees often with the large model, but it spends memory on the drafter and helps less once "
        "the card is saturated. Measure time to first token and tokens per second before and after each "
        "change, with the prompt lengths you really serve, and keep the setting that your own numbers support."
    )
    script = (
        "Here is a load test.\n\n```python\nimport asyncio\n\n\nasync def worker(client, prompt):\n"
        "    return await client.post('/v1/completions', json={'prompt': prompt})\n```"
    )
    return [
        (
            121,
            "chatgpt",
            "LoRA for support tickets",
            [
                ("user", "How does LoRA fine-tuning keep the base model frozen?"),
                (
                    "assistant",
                    "LoRA adds small low-rank matrices beside the frozen weights and trains only those.",
                ),
            ],
        ),
        (
            108,
            "chatgpt",
            "LoRA data size",
            [
                ("user", "How much training data does LoRA fine-tuning need for a narrow task?"),
                ("assistant", "Often a few thousand clean examples. Hold some out to check for overfitting."),
            ],
        ),
        (
            24,
            "chatgpt",
            "KV cache memory",
            [
                ("user", "I think the KV cache size does not depend on the batch size. Is that right?"),
                (
                    "assistant",
                    (
                        "Not quite. The KV cache grows with every sequence in the batch and with each token "
                        "of context, so batch size multiplies it."
                    ),
                ),
                ("user", "How does the KV cache grow with context length?"),
                ("assistant", "Linearly: each new token stores one key and one value per layer and head."),
            ],
        ),
        (
            15,
            "claude",
            "Serving plan",
            [
                ("user", transfer),
                ("assistant", long_answer),
                ("user", "Great, thanks!"),
                ("assistant", "You're welcome."),
                ("user", "Write a Python script that load tests my vLLM server with many users."),
                ("assistant", script),
                ("user", "ok"),
            ],
        ),
        (
            9,
            "gemini",
            "KV cache layout",
            [
                ("user", "I still don't understand how paged attention lays out the KV cache in memory."),
                (
                    "assistant",
                    (
                        "It splits the cache into fixed blocks and keeps a table that maps each sequence "
                        "to its blocks."
                    ),
                ),
                ("user", "Can the KV cache be shared between requests with the same system prompt?"),
                ("assistant", "Yes, with prefix caching the shared blocks are stored once."),
            ],
        ),
        (
            5,
            "claude",
            "Engine choice",
            [
                ("user", "Which engine should serve our structured output traffic?"),
                ("assistant", "I recommend SGLang for this, because it reuses shared prefixes."),
                ("user", "Are you sure that holds when the prompts differ?"),
                ("assistant", "With no shared prefix, the advantage mostly disappears."),
                ("user", "I tested it on our prompts and that matches what you said."),
                ("assistant", "Good. Keep the measurement with your notes."),
                ("user", "I'll go with SGLang for the structured output route."),
                ("assistant", "Sensible."),
                ("user", "I'll benchmark the prefix cache hit rate tomorrow."),
            ],
        ),
        (
            2,
            "chatgpt",
            "Serving plan, second opinion",
            [
                ("user", transfer),
                ("assistant", "Enable continuous batching first, then test speculative decoding."),
                ("user", "How does the KV cache grow with context length?"),
                ("assistant", "It grows linearly with the number of tokens kept."),
            ],
        ),
        (
            1,
            "chatgpt",
            "GPU prices",
            [
                ("user", "Research the cheapest H100 cloud providers for our load tests."),
                ("assistant", "Prices change often, so check each provider's page before you book."),
                ("user", "What will the hourly H100 price be next quarter?"),
                ("assistant", "I don't know: there is no reliable information about future prices."),
                ("user", "I figured out that our test prompts were much shorter than production ones."),
                ("assistant", "That would make the earlier numbers optimistic."),
            ],
        ),
    ]


def _import(conn: sqlite3.Connection, now: datetime) -> None:
    for days, origin, title, messages in _chats():
        body = {
            "title": title + TAG,
            "origin": origin,
            "created_at": clock.iso(now - timedelta(days=days, hours=2)),
            "messages": [{"role": role, "content": text} for role, text in messages],
        }
        shown = importer.preview(
            conn, {"files": [{"name": "sample.json", "content": json.dumps(body)}]}, timer=False
        )
        choices = [{"temp_id": c["temp_id"]} for c in shown["conversations"]]
        importer.confirm(conn, shown["preview_id"], choices)


def _projects(conn: sqlite3.Connection, now: datetime) -> dict[str, str]:
    def at(days: int) -> str:
        return clock.iso(now - timedelta(days=days))

    specs = {
        "gateway": (
            {
                "name": "Inference gateway" + TAG,
                "status": "active",
                "stage": "Load testing",
                "description": "Fictional: one API in front of the team's model servers.",
                "technologies": ["vLLM", "SGLang", "CUDA kernels", "Triton kernel"],
                "repos": ["sample-owner/inference-gateway"],
                "started_at": at(75),
            },
            [
                (40, "decision", "Serve one model per card", None),
                (10, "problem", "Out of memory with long prompts at 32 concurrent users", None),
                (6, "pending_decision", "Move prefill to a second card or keep one card", None),
                (3, "milestone", "First load test with 32 users", None),
            ],
        ),
        "assistant": (
            {
                "name": "Support assistant" + TAG,
                "status": "completed",
                "stage": "In use",
                "description": "Fictional: answers support questions from the team's notes.",
                "technologies": ["FastAPI", "Postgres", "pgvector"],
                "repos": [],
                "started_at": at(150),
                "ai_share_owner": 0.7,
            },
            [(100, "milestone", "Released to the support team", None)],
        ),
        "kernels": (
            {
                "name": "Custom attention kernel" + TAG,
                "status": "idea",
                "description": "Fictional: write a faster attention kernel.",
                "technologies": ["FlashAttention"],
                "repos": [],
            },
            [],
        ),
    }
    ids = {}
    for key, (body, events) in specs.items():
        ids[key] = projects.create(conn, body)["id"]
        conn.execute("UPDATE projects SET created_at=? WHERE id=?", (at(75), ids[key]))
        conn.execute("UPDATE project_events SET at=? WHERE project_id=?", (at(75), ids[key]))
        for days, kind, title, details in events:
            projects.add_event(
                conn, ids[key], {"kind": kind, "title": title, "details": details, "at": at(days)}
            )
        last = min((e[0] for e in events), default=75)
        conn.execute("UPDATE projects SET last_activity_at=? WHERE id=?", (at(last), ids[key]))
    return ids


def _experiments(conn: sqlite3.Connection, now: datetime, project: str) -> None:
    base = {
        "project_id": project,
        "model_name": "Nimbus 32B",
        "model_version": "1.0",
        "gpu": "H100",
        "gpu_count": 1,
        "gpu_memory_gb": 80,
        "engine": "vLLM",
        "engine_version": "sample",
        "context_length": 8192,
        "hourly_cost_usd": 2.5,
    }
    eagle = {"method": "EAGLE", "draft_model": "Nimbus EAGLE head", "num_speculative_tokens": 3}
    runs = [
        (
            44,
            {
                "title": "GGUF on the desk card",
                "model_name": "Nimbus 8B",
                "gpu": "RTX 4090",
                "gpu_memory_gb": 24,
                "engine": "llama.cpp",
                "quantisation": "GGUF Q4_K_M",
                "concurrency": 1,
                "decode_tps": 62,
                "ttft_ms": 210,
                "hourly_cost_usd": None,
            },
        ),
        (
            30,
            {
                "title": "Baseline, 8 users",
                "quantisation": "fp16",
                "concurrency": 8,
                "prefill_tps": 9800,
                "decode_tps": 190,
                "aggregate_tps": 1450,
                "ttft_ms": 420,
                "memory_used_gb": 71,
            },
        ),
        (
            12,
            {
                "title": "AWQ, 32 users",
                "quantisation": "AWQ",
                "concurrency": 32,
                "aggregate_tps": 2890,
                "ttft_ms": 610,
                "memory_used_gb": 58,
            },
        ),
        (
            8,
            {
                "title": "AWQ with EAGLE, 32 users",
                "quantisation": "AWQ",
                "concurrency": 32,
                "spec_decoding": eagle,
                "aggregate_tps": 3120,
                "ttft_ms": 580,
                "memory_used_gb": 66,
            },
        ),
        (
            6,
            {
                "title": "AWQ with EAGLE, 8 users",
                "quantisation": "AWQ",
                "concurrency": 8,
                "spec_decoding": eagle,
                "aggregate_tps": 1980,
                "ttft_ms": 300,
            },
        ),
        (
            4,
            {
                "title": "SGLang with a draft model",
                "engine": "SGLang",
                "status": "failed",
                "failure_reason": "Out of memory while loading the draft model",
                "quantisation": "AWQ",
                "concurrency": 32,
            },
        ),
    ]
    for days, extra in runs:
        body = {**base, "run_at": clock.iso(now - timedelta(days=days)), **extra}
        created = experiments.create(conn, {k: v for k, v in body.items() if v is not None})
        conn.execute("UPDATE experiments SET created_at=? WHERE id=?", (body["run_at"], created["id"]))


_ACTIVITIES = [
    # days ago, kind, title, minutes, ai_assisted, project key
    (58, "studied", "Read about how GPUs schedule threads", 50, "none", None),
    (51, "built", "Gateway request router", 180, "most", "gateway"),
    (45, "worked", "Set up the desk GPU for local tests", 90, "none", None),
    (37, "researched", "Compared serving engines", 70, "some", "gateway"),
    (33, "solved", "Fixed a CUDA version mismatch", 60, "some", "gateway"),
    (29, "built", "Load test harness", 150, "most", "gateway"),
    (22, "studied", "Notes on tensor parallelism", 40, "none", None),
    (19, "worked", "Wrote the on-call runbook", 45, "none", "assistant"),
    (14, "built", "Metrics dashboard for token throughput", 120, "some", "gateway"),
    (11, "problem", "Latency spikes when long prompts arrive", 30, "none", "gateway"),
    (7, "worked", "Tuned batch limits after the load test", 80, "none", "gateway"),
    (3, "built", "Retry and timeout handling in the gateway", 110, "some", "gateway"),
    (1, "unfinished", "Cost per million tokens report", 25, "some", "gateway"),
    (0, "studied", "Skimmed the paged attention section of the vLLM paper", 20, "none", None),
]


def _activities(conn: sqlite3.Connection, today: datetime, ids: dict[str, str]) -> None:
    for days, kind, title, minutes, assisted, key in _ACTIVITIES:
        activities.create(
            conn,
            {
                "day": clock.local_day(today - timedelta(days=days), clock.tz(conn)),
                "kind": kind,
                "title": title + TAG,
                "minutes": minutes,
                "ai_assisted": assisted,
                "project_id": ids.get(key) if key else None,
            },
        )


# days ago, kind, title, url slug, status, extra
_RESOURCES = [
    (48, "paper", "Speculative sampling, explained", "spec-sampling", "read", {}),
    (35, "course", "GPU programming with CUDA", "cuda-course", "reading", {"progress": 0.4}),
    (30, "book", "Systems performance notes", "performance-book", "reading", {"progress": 0.2}),
    (21, "repo", "Sample inference benchmark suite", "bench-suite", "unread", {}),
    (16, "article", "How continuous batching works", "continuous-batching", "read", {}),
    (12, "video", "Talk on KV cache design", "kv-talk", "unread", {}),
    (10, "tweet", "Thread on EAGLE drafters", "eagle-thread", "unread", {}),
    (8, "reddit", "Report of memory use with AWQ", "awq-report", "read", {}),
    (6, "idea", "Route long prompts to a separate card", None, "unread", {}),
    (4, "note", "Questions about acceptance in drafting", None, "unread", {}),
    (2, "bookmark", "Cloud GPU price list", "gpu-prices", "unread", {}),
]


def _resources(conn: sqlite3.Connection, now: datetime) -> None:
    for days, kind, title, slug, status, extra in _RESOURCES:
        created = library.create(
            conn,
            {
                "kind": kind,
                "title": title + TAG,
                "url": f"https://example.com/sample/{slug}" if slug else None,
                "read_status": status,
                **extra,
            },
        )
        stamp = clock.iso(now - timedelta(days=days))
        conn.execute("UPDATE resources SET saved_at=? WHERE id=?", (stamp, created["id"]))


def seed(conn: sqlite3.Connection, *, now: datetime) -> None:
    """Fill an empty sample database with fictional personal data. Does nothing if it has any."""
    if conn.execute("SELECT 1 FROM projects UNION ALL SELECT 1 FROM conversations LIMIT 1").fetchone():
        return
    settings_store.update(
        conn,
        {
            "used_models": ["Nimbus 32B", "Nimbus 8B"],
            "used_providers": ["Sample Cloud"],
            "startup": {"name": "Sample startup (fictional)", "focus": ["GPU inference", "cost per token"]},
        },
    )
    ids = _projects(conn, now)
    _experiments(conn, now, ids["gateway"])
    _activities(conn, now, ids)
    _resources(conn, now)
    _import(conn, now)
    knowledge.recompute(conn)
