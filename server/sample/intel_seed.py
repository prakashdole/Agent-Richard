"""Fictional intelligence data for the sample workspace.

Every company, model, product, number and link here is invented. Titles carry "[Sample]",
links point to example.org and every stored fact says "Sample data (fictional)". The items go
through the same pipeline as real ones, so each view shows what it would really do.
"""

import json
import sqlite3
from datetime import datetime, timedelta

from server import clock
from server.intel import alerts, bench, catalog, developments, modelsdb, pipeline, technologies
from server.intel.adapters import Item
from server.intel.bootstrap import set_state
from server.intel.context import Context

SITE = "https://example.org/sample"
NAME = "Sample data (fictional)"
COMPANIES = [
    ("nimbus-forge", "Nimbus Forge (sample)", "lab", ["Nimbus Forge", "Nimbus"]),
    ("quillon-labs", "Quillon Labs (sample)", "lab", ["Quillon Labs", "Quillon", "Quill-7"]),
    ("orchard-institute", "Orchard Institute (sample)", "lab", ["Orchard Institute", "Orchard"]),
]
SOURCES = [
    ("sample-nimbus", "Sample: Nimbus Forge announcements", "announcements", "nimbus-forge"),
    ("sample-quillon", "Sample: Quillon Labs announcements", "announcements", "quillon-labs"),
    ("sample-papers", "Sample: research papers", "papers", None),
    ("sample-community", "Sample: community forum", "social", None),
    ("sample-releases", "Sample: engine releases", "releases", None),
]


def _definitions(conn: sqlite3.Connection, now: datetime) -> None:
    for company_id, name, kind, aliases in COMPANIES:
        conn.execute(
            "INSERT OR IGNORE INTO companies(id, name, kind, url, aliases_json, watched) VALUES (?,?,?,?,?,1)",
            (company_id, name, kind, f"{SITE}/{company_id}", json.dumps(aliases)),
        )
    # Real sources stay off in the sample workspace; it never fetches anything.
    conn.execute("UPDATE sources SET enabled=0 WHERE id != 'manual'")
    for source_id, name, category, company in SOURCES:
        conn.execute(
            "INSERT OR IGNORE INTO sources(id, name, kind, category, platform, url, enabled, interval_minutes, "
            "company_id, adapter, last_attempt_at, last_success_at, next_attempt_at) "
            "VALUES (?,?,'sample',?,'sample',?,1,180,?,'sample',?,?,?)",
            (
                source_id,
                name,
                category,
                f"{SITE}/{source_id}",
                company,
                clock.iso(now - timedelta(minutes=40)),
                clock.iso(now - timedelta(minutes=40)),
                clock.iso(now + timedelta(minutes=140)),
            ),
        )
    conn.execute(
        "UPDATE sources SET last_error_code='rate_limited', last_error_message=?, failures=3, "
        "last_success_at=? WHERE id='sample-releases'",
        ("Sample: the source's rate limit was reached.", clock.iso(now - timedelta(days=2))),
    )
    conn.execute("DELETE FROM watchlists")
    conn.execute(
        "INSERT INTO watchlists(id, name, companies_json, topics_json, models_json, notify_json, created_at, "
        "updated_at) VALUES ('wl_sample', 'Sample labs', ?, '[\"speculative-decoding\"]', '[]', ?, ?, ?)",
        (
            json.dumps(["nimbus-forge", "quillon-labs"]),
            json.dumps({"breaking": True, "models": True, "papers": True, "pricing": True,
                        "github": True, "people": True}),
            clock.iso(now),
            clock.iso(now),
        ),
    )  # fmt: skip


def _items(now: datetime) -> list[tuple[str, Item]]:
    def item(source, key, title, summary, hours, *, item_type="announcement", platform="sample",
             url=None, engagement=None, raw=None):  # fmt: skip
        link = url or f"{SITE}/{key}"
        return source, Item(
            native_id=key,
            url=link,
            title=f"[Sample] {title}",
            summary=summary,
            published_at=clock.iso(now - timedelta(hours=hours)),
            platform=platform,
            item_type=item_type,
            engagement=engagement or {},
            raw=raw or {},
        )

    def post(key, title, summary, hours, points=None, target=None):
        return item(
            "sample-community", key, title, summary, hours, item_type="post", platform="forum",
            engagement={"hn_points": points} if points else {}, raw={"target": target} if target else {},
        )  # fmt: skip

    def paper(key, title, abstract, days, upvotes=None, code=None):
        return item(
            "sample-papers", key, title, abstract, days * 24, item_type="paper",
            engagement={"hf_upvotes": upvotes} if upvotes else {},
            raw={"authors": ["A. Example", "B. Placeholder"], **({"code_url": code} if code else {})},
        )  # fmt: skip

    nimbus = f"{SITE}/nimbus-32b-v2"
    out = [
        item("sample-nimbus", "nimbus-32b-v2", "Introducing Nimbus 32B v2, an open-weight reasoning model",
             "Nimbus Forge releases Nimbus 32B v2 today with a 128,000 token context. It reduces KV cache "
             "memory by 30% compared with Nimbus 32B on H100. Weights are available under a sample licence.", 7),
        post("forum-nimbus", "Nimbus 32B v2 is out and the KV cache is much smaller",
             "Early impressions look great and faster than the previous version.", 5, 420, nimbus),
        post("forum-repro", "We reproduced the Nimbus 32B v2 memory claim on H100",
             "We tested it with vLLM at batch size 32 on one H100: memory fell 28% over 200 prompts.", 3,
             90, nimbus),
        item("sample-releases", "sampleserve-0.9",
             "SampleServe 0.9 adds a KV cache fix for long prompts in vLLM-compatible serving",
             "Fixes out of memory errors with long prompts at high concurrency; adds EAGLE-3 speculative "
             "decoding for H100 and MI300X.", 20, item_type="release",
             raw={"repo": "sample-lab/sampleserve", "tag": "v0.9"}),
        paper("paper-draft", "Smaller acceptance heads for draft-and-verify speculative decoding",
              "We propose a smaller acceptance head for speculative decoding. We show 1.8x decode throughput "
              "on H100 across 3 benchmarks. However, the gain disappears for random prompts.", 1, 64,
              "https://github.com/sample-lab/acceptance-heads"),
        paper("paper-prefix", "A replication study: prefix caching does not improve random workloads",
              "We failed to reproduce earlier speedups: prefix caching does not improve throughput when "
              "prompts share no prefix. We evaluate 4 datasets.", 4, 12),
        item("sample-quillon", "quill-lipread", "Quill-7 Reason reconstructs shredded documents in a demo video",
             "A demo video shows the model reassembling a shredded page. No method or evaluation is "
             "published.", 30),
        post("forum-rumour", "Rumour: Quillon Labs preparing a larger model; some say great, others are concerned",
             "Unconfirmed sources say a launch may follow next quarter.", 9, 150),
        item("sample-nimbus", "sample-cloud-price", "Sample Cloud cuts Nimbus 32B API prices by 40%",
             "Input and output prices for Nimbus 32B on Sample Cloud fall by 40% from today.", 15),
        item("sample-quillon", "quillon-funding", "Quillon Labs raises $40 million Series A",
             "The funding round will pay for GPU capacity and hiring.", 50),
        post("forum-hardware", "New accelerator Harrow H1 with 192 GB HBM4 announced",
             "A fictional accelerator aimed at inference workloads.", 28, 210),
        item("sample-quillon", "quill-terminal", "Quillon launches a coding agent for terminals",
             "A new coding agent with a free tier and usage limits.", 70),
        item("sample-releases", "kv-inspector", "sample-lab/kv-inspector: see how your KV cache is used",
             "Open-source tool to visualise KV cache blocks while serving.", 40, item_type="repo",
             raw={"repo": "sample-lab/kv-inspector"}),
        post("forum-dispute", "Failed to reproduce the Quill-7 shredded document demo",
             "I could not reproduce it: the demo is misleading without the preprocessing.", 2, 75,
             f"{SITE}/quill-lipread"),
    ]  # fmt: skip
    # A few weeks of history so the radar has something honest to show a trend from.
    for week, count in ((7, 1), (6, 1), (5, 1), (4, 2), (3, 2), (2, 3), (1, 4)):
        for number in range(count):
            key = f"history-{week}-{number}"
            title = f"Study {week}.{number} of speculative decoding on small serving clusters"
            abstract = "We present measurements of speculative decoding with draft models on shared GPUs."
            out.append(paper(key, title, abstract, week * 7 + number))
    out.append(paper("paper-old-rl", "Reward models for long reinforcement learning runs",
                     "We propose a training method with RLVR on sample tasks.", 25))  # fmt: skip
    return out


def _models(conn: sqlite3.Connection, now: datetime) -> dict[str, str]:
    def model(name, developer, days, **facts):
        categories = facts.pop("categories")
        return modelsdb.upsert(
            conn,
            name=name,
            developer=developer,
            origin="sample",
            url=f"{SITE}/models/{name.lower().replace(' ', '-')}",
            facts={"release_date": (now - timedelta(days=days)).date().isoformat(), **facts},
            categories=categories,
            source_name=NAME,
        )

    ids = {
        "Nimbus 32B": model("Nimbus 32B", "nimbus-forge", 120, open_weights=True, params_total_b=32.0,
                            context_input_tokens=32000, architecture="MoE",
                            categories=["open_weight"]),
        "Nimbus 32B v2": model("Nimbus 32B v2", "nimbus-forge", 0, open_weights=True, params_total_b=32.0,
                               params_active_b=8.0, context_input_tokens=128000, architecture="MoE",
                               categories=["open_weight", "reasoning"],
                               **{"capabilities.tools": True, "capabilities.reasoning": True,
                                  "deployment.vram_gb": 40.0,
                                  "availability.license": "Sample licence"}),
        "Nimbus 8B": model("Nimbus 8B", "nimbus-forge", 200, open_weights=True, params_total_b=8.0,
                           context_input_tokens=32000, categories=["open_weight", "small"]),
        "Quill-7 Reason": model("Quill-7 Reason", "quillon-labs", 6, open_weights=False,
                                context_input_tokens=400000, categories=["proprietary", "reasoning"],
                                **{"capabilities.vision": True, "availability.api": True}),
        # Its developer is no listed lab, so the community label has something to show.
        "Finch 3B (sample)": model("Finch 3B (sample)", "sample-hobbyist", 2, open_weights=True,
                                   params_total_b=3.0, categories=["open_weight", "small"]),
    }  # fmt: skip
    conn.execute(
        "UPDATE models SET previous_model_id=? WHERE id=?", (ids["Nimbus 32B"], ids["Nimbus 32B v2"])
    )
    return ids


def _scores(conn: sqlite3.Connection, ids: dict[str, str]) -> None:
    rows = [
        ("gpqa", "Nimbus 32B", 61.0, "independent", "high"),
        ("gpqa", "Nimbus 32B v2", 68.5, "independent", "high"),
        ("gpqa", "Quill-7 Reason", 79.0, "company", "max"),
        ("swe-bench", "Nimbus 32B", 42.0, "independent", "high"),
        ("swe-bench", "Nimbus 32B v2", 51.0, "independent", "high"),
        ("aime", "Nimbus 32B v2", 74.0, "company", "high"),
        ("aime", "Quill-7 Reason", 88.0, "company", "max"),
    ]
    for benchmark, name, score, reporter, effort in rows:
        bench.add_result(
            conn,
            {
                "benchmark_id": benchmark,
                "model_id": ids[name],
                "score": score,
                "reported_by": reporter,
                "source_url": f"{SITE}/scores/{benchmark}",
                "source_name": NAME,
                "config": {"benchmark_version": "sample-1", "reasoning_budget": effort},
                "notes": "Fictional sample score.",
            },
        )


def _market(conn: sqlite3.Connection, now: datetime) -> None:
    def price(name, provider, kind, value, days, gpu=None):
        unit = "per_hour" if kind == "gpu_hour" else "per_1m_tokens"
        catalog.record_price(
            conn,
            {
                "model_name": name,
                "provider": provider,
                "kind": kind,
                "price": value,
                "unit": unit,
                "gpu": gpu,
                "observed_at": clock.iso(now - timedelta(days=days)),
                "source_url": f"{SITE}/prices",
                "source_name": NAME,
            },
        )

    for kind, old, new in (("input", 0.60, 0.36), ("output", 2.40, 1.44)):
        price("Nimbus 32B", "Sample Cloud", kind, old, 45)
        price("Nimbus 32B", "Sample Cloud", kind, new, 0.6)
    price("Nimbus 32B", "Example Compute", "input", 0.50, 30)
    price("Nimbus 32B", "Example Compute", "output", 1.80, 30)
    price(None, "Sample Cloud", "gpu_hour", 2.40, 40, "H100")
    price(None, "Sample Cloud", "gpu_hour", 2.10, 3, "H100")
    price(None, "Example Compute spot", "gpu_hour", 1.60, 5, "H100")

    def repo(name, stars, week_ago, created, pushed, description, topics):
        catalog.upsert_repo(
            conn,
            {
                "id": name,
                "url": f"https://github.com/{name}",
                "description": f"Fictional sample repository. {description}",
                "stars": stars,
                "forks": stars // 12,
                "language": "Python",
                "topics": topics,
                "created_at": clock.iso(now - timedelta(days=created)),
                "pushed_at": clock.iso(now - timedelta(days=pushed)),
                "archived": False,
            },
        )
        if week_ago is not None:
            day = (now - timedelta(days=8)).date().isoformat()
            conn.execute("INSERT OR REPLACE INTO repo_snapshots VALUES (?,?,?)", (name, day, week_ago))

    repo("sample-lab/sampleserve", 5200, 4100, 400, 0, "Model serving engine.", ["inference", "llm"])
    repo("sample-lab/kv-inspector", 900, None, 12, 1, "KV cache visualiser.", ["inference"])
    repo("sample-lab/old-router", 300, 298, 900, 300, "Request router.", ["llm"])
    catalog.upsert_release(
        conn,
        {
            "repo_id": "sample-lab/sampleserve",
            "tag": "v0.9",
            "name": "SampleServe 0.9 (fictional)",
            "published_at": clock.iso(now - timedelta(hours=20)),
            "url": f"{SITE}/sampleserve-0.9",
            "highlights": [
                "KV cache fix for long prompts at high concurrency",
                "EAGLE-3 speculative decoding on H100 and MI300X",
            ],
        },
    )


def seed(conn: sqlite3.Connection, *, now: datetime) -> None:
    """Fill an empty sample workspace. Does nothing when sample items already exist."""
    if conn.execute("SELECT 1 FROM items WHERE source_id LIKE 'sample-%' LIMIT 1").fetchone():
        return
    _definitions(conn, now)
    ids = _models(conn, now)
    stored = []
    for source_id, item in _items(now):
        stored += pipeline.store_items(conn, source_id, [item])
    pipeline.process(conn, stored)
    _scores(conn, ids)
    _market(conn, now)
    # Suggested merges are how reposts look; link the models their developments are about.
    for model_id in ids.values():
        row = conn.execute(
            "SELECT id FROM developments WHERE status='active' AND instr(models_json, ?) > 0 "
            "ORDER BY kind='model_release' DESC, event_at DESC LIMIT 1",
            (json.dumps(model_id),),
        ).fetchone()
        if row:
            conn.execute("UPDATE models SET development_id=? WHERE id=?", (row[0], model_id))
    conn.execute(
        "UPDATE sources SET item_count=(SELECT count(*) FROM items i WHERE i.source_id=sources.id) "
        "WHERE id LIKE 'sample-%'"
    )
    paper = conn.execute(
        "SELECT development_id FROM papers WHERE title LIKE '%replication study%'"
    ).fetchone()
    if paper:
        conn.execute(
            "INSERT OR IGNORE INTO marks(entity_type, entity_id, saved, seen_at, hidden, updated_at) "
            "VALUES ('development', ?, 0, ?, 0, ?)",
            (paper[0], clock.iso(now - timedelta(days=3)), clock.iso(now)),
        )
    set_state(conn, "previous_visit_at", clock.iso(now - timedelta(days=4)))
    set_state(conn, "last_visit_at", clock.iso(now - timedelta(days=2)))
    technologies.refresh(conn)


def rescore(conn: sqlite3.Connection) -> None:
    """Run after the personal sample exists, so relevance and alerts reflect it."""
    ctx = Context(conn)
    for row in conn.execute("SELECT id FROM developments WHERE status='active'").fetchall():
        developments.refresh(conn, row[0], ctx)
    alerts.raise_alert(
        conn,
        "price_drop",
        "[Sample] Nimbus 32B input price fell 40% at Sample Cloud",
        "$0.6 → $0.36 per 1M tokens",
        "price",
        "sample",
        "sample:price",
    )
