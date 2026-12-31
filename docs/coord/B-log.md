# Worker B log (platform + AI Intelligence)

## Contract deltas (additive only)

- `server.jobs` (not in §11, used by C): `register(kind, handler)` where
  `handler(conn, payload, job) -> dict | None`; `enqueue(conn, kind, payload, *, dedupe_key=None)`
  (does not commit); raise `jobs.Retry(message, code, retry_after)` or `jobs.Fail(message, code)`.
- `server.providers`: `complete_json(..., meta: dict | None = None)` fills `meta` with the exact
  request and cost; `preview(task, system, user_payload, schema, max_output_tokens)` returns the
  request and maximum cost without sending. The reservation is committed on `conn` before the call.
- `server.net.fetch` also takes `method`, `data`, `auth`, `public`, `max_redirects`.
- `server.deps` also exports `offset_of(cursor)` and `page(items, total, offset)`.
- Guard: `POST /imports/upload` is passed through unbuffered (header checks still apply; the
  handler enforces its own cap). Replay responses are never stored for `/export`,
  `/imports/preview`, `/imports/upload`, `/imports/index/*` and `/imports/*/analyse-external`.
- Tables named `import_*` are treated as staging caches: never exported, emptied by a restore.
- New endpoints: `POST /intel/companies`, `PATCH /intel/companies/{id}`.
- List endpoints that §9 shows as arrays (`/intel/benchmarks`, `/engines`, `/prices/history`,
  `/prices/changes`, `/prices/cheapest`, `/watchlists`) return the §5 `{items, next_cursor, total}`.
- Extra fields: `Settings.openreview_venue`, `Settings.x_queries`, `providers.fireworks.missing`;
  `SourceStatus.url`, `.interval_minutes`; `/home` `sources.never_run`;
  `DevelopmentDetail.credibility_reason`, `.sentiment`, `.can_undo`; source `suggested`,
  `merge_basis`; `ModelDetail.developer_id`, `.marks`.
- Extra filters: `subkind`, `evidence` on developments; `category`, `open_weights` on models;
  `tag` on papers; `maintenance` on repos; `gpu` on prices.
- `global_score` leaves out personal relevance; `personal_score` leaves out global importance
  (`docs/ranking.md`).
- Remote mode reads `RICHARD_SESSION_SECRET` (16+ characters) as an HTTP Basic password.
- `GET /api/v1/openapi.json` needs `X-Richard: 1`; `uv run python -m server --openapi` prints it.

## What works (2026-12-31)

- Platform: migrations, per-workspace SQLite (0600, WAL), guard, errors, idempotency, SPA serving,
  settings, marks, notes, alerts, search, jobs with leases and retries, scheduler, usage, export,
  encrypted export, restore, scoped deletion, sample workspace, README.
- Intelligence: every §9 endpoint with a response model; adapters; grouping with merge, split and
  undo; classification; evidence; claims; models, papers, capabilities, technologies, repos,
  releases, prices, benchmarks and comparison; companies and watchlists; ranking; home; briefings.

## Measured

- `uv run ruff check server tests`: passes.
- `uv run pytest` (offline): 419 passed (B: 85 platform, 75 intel; C: 259). `tests/e2e` is A's and
  was not run.
- Performance on this Mac, over HTTP, 1,030 developments, 234 concepts, C's sample record,
  50 warm requests each:

  | Request | p50 | p95 | max |
  |---|---|---|---|
  | `/home` | 75 ms | 92 ms | 100 ms |
  | `/briefing?period=week` | 32 ms | 44 ms | 52 ms |
  | `/intel/developments?limit=50` | 8 ms | 10 ms | 10 ms |
  | `/intel/developments?sort=relevance&limit=200` | 65 ms | 77 ms | 82 ms |
  | `/search?q=speculative` | 2 ms | 3 ms | 3 ms |

- Live keyless smoke (`docs/sources.md`): 0 failures; 708 developments, 196 papers, 535 models,
  103 repos, 939 prices, 1,571 benchmark scores.
- Live server on 8791: refreshed three sources through the API, restarted, data persisted; log
  held no private text. Server stopped.

## Fixture-only and credential-dependent

- **Reddit, X**: need the owner's credentials. Fixtures are hand-written; never run live.
- **Fireworks**: tested with a fake transport only. No paid call.
- **YouTube**: adapter is the feed parser; the source is off (`robots.txt`).
- **OpenReview**: not implemented (needs an account).
- **Upload path**: the guard rule is tested; C's handler is not part of this report.

## Known defects and limits

- The extraordinary-capability feed is thin: keyword rules found 1 capability in 708 live
  developments. The owner can add entries.
- Many company research posts classify as `other`. All rules are English keywords.
- "New models" includes community uploads that trend on Hugging Face (listed after known labs).
- Title-similarity grouping can miss paraphrases; its merges are marked suggested.
- Technology trends read "insufficient data" until about 5 weeks of history; star growth needs 7 days.
- No scores for Humanity's Last Exam, ARC-AGI-2, GAIA and the others listed in `docs/sources.md`.
- Stored `personal_score` (which C's connections use to order candidates) refreshes every 6 hours
  or when ranking settings change; lists and `/home` compute it live.
- Relevance sort looks at the newest 2,000 matching developments.
- Unauthenticated GitHub limits are shared by everything on the same IP; they ran out once during
  testing. `RICHARD_GITHUB_TOKEN` avoids that.
- Remote mode is plain HTTP; use a tunnel or TLS proxy.

## Round 2 (2026-12-31)

### Contract deltas (additive only)

- X spending (D12): `providers.x`; `social.x`; `SourceStatus.state` value `blocked` and field
  `reason`; `/home` `sources.blocked`; `usage.reserve_many`; `usage.report(conn, {provider: cap})`
  with a `providers` map and `entries[].posts_read`; migration `0003_usage_posts.sql`; the X refresh
  answers 409 `budget` or `not_configured`. Env: `RICHARD_X_USD_PER_POST_READ`,
  `RICHARD_X_RATES_CHECKED_ON`, `RICHARD_X_MONTHLY_CAP_USD` (default 0).
- X accounts (D17): default `x_queries` is the topic query plus 33 handles in two queries; the
  newest post id per query is sent as `since_id`. The sample workspace has no X queries.
- New source `hacker-news-capabilities`.
- `ModelSummary.community`; `GET /intel/models?community=0|1`; `/home` new models list labs first
  with at most 2 community models.
- `BenchmarkResult.attribution` and top-level `attributions` on `/intel/benchmarks`,
  `/intel/benchmarks/results`, `/intel/compare`.

### Measured

- `uv run ruff check server tests`: passes.
- `uv run pytest tests --ignore=tests/e2e`: 546 passed (platform 103, intel 129, personal 314).
- Live keyless smoke (`docs/sources.md`): 0 failures; 22 capability records (was 0 on the same
  sources); `other` 25 of 712 developments (was 200 of 697).

### Limits

- Capability claims are English keyword matches on titles and first sentences. They miss claims that
  name no AI ("The abc conjecture [pdf]") and include anecdotes; every record stays `demo_only`
  until someone reproduces it.
- X has only run against a fake transport.

## Round 3 (2026-12-31)

### Shape changes (for A)

- `/home` `since`: `{previous_visit_at: str|null, window_from: str, first_visit: bool, count, by_kind,
  top}`. On a first visit `previous_visit_at` stays null and `count`, `by_kind`, `top` cover Today's
  window, which starts at `window_from`. Otherwise `window_from` equals `previous_visit_at`.
- `SourceStatus.reason` is also filled for `failing` and `stale` sources.
- `Capability.what_happened` is null when no source says more than the title.
- `sentiment` on `DevelopmentSummary` is still missing: see B-requests 5.

### Other changes

- Claims about the same named mathematical result are grouped as a suggested match (splittable).
  Erdős problems count as claims and have their own search.
- The sample workspace has one community model, "Finch 3B (sample)", with no benchmark credit.

### Measured

- `uv run ruff check server tests`: passes.
- `uv run pytest tests --ignore=tests/e2e`: 577 passed (platform 103, intel 142, personal 332).
- No live smoke this round. Replaying the matching rule over the previous run's 712 developments
  joins the two Poincaré and the two Birch and Swinnerton-Dyer records and nothing else.

## Round 4 (2026-12-31)

### Shape changes (for A)

- `GET /intel/developments?new_since_visit=1` (default false). After a visit: `first_seen_at` later
  than `previous_visit_at` and `event_at` at most 3 days older than it. On a first visit: `event_at`
  at or after `since.window_from`, worked out again at request time. No upper bound. It combines
  with every other filter; visibility is the feed's usual one.
- One rule (`serialize.new_rule`) now serves `/home` `since`, this filter and
  `is_new_since_visit`. Before, they disagreed on a first visit: `since` counted Today's window
  while the flag was false for everything. The flag is now true for that window, for models too.
- The sample's rumour post is reworded, so the lexicon scores it `mixed`.

### Measured

- `uv run ruff check server tests`: passes.
- `uv run pytest tests --ignore=tests/e2e`: 583 passed (platform 103, intel 145, personal 335).
- No live smoke and no server; `tests/e2e` was not run.

## Round 5 (2026-12-31)

### Semantics of `from` / `to`

- A bare `YYYY-MM-DD` is that whole calendar day in the owner's timezone. A datetime stays exact and
  inclusive (UTC if it names no offset). An unreadable value is ignored.
- One helper, `clock.bounds(from, to, tz)`, serves developments, papers, capabilities and models;
  `clock.day_of(value, tz)` serves `/search` and the days Richard writes into the search index.
  Release dates and a day-only `discovered_at` compare as days.
- Today's 14-day lists and briefings count whole local days.
- Before, papers, capabilities and models also cut a datetime down to its date.
- Search rows indexed before this change keep the UTC day until they are re-indexed. The same holds
  after the owner changes timezone.

### Measured

- `uv run ruff check server tests`: passes.
- `uv run pytest tests --ignore=tests/e2e`: 603 passed (platform 103, intel 165, personal 335).
- No live smoke and no server; `tests/e2e` was not run.
