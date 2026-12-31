# Richard v2 build contract

Owner: lead (orchestrator). Version 1, 2026-12-31. Read `docs/SPEC.md` first: it is the product. This file fixes the shared decisions so three workers can build in parallel without editing each other's files. If something here is wrong or blocks you, do not silently diverge: follow the "Changing the contract" rule at the end.

## 1. What we are building

Richard is a private, single-owner, local web app with exactly two functions, **Personal Tracking** (SPEC §1) and **AI Intelligence** (SPEC §2), plus the connections between them (SPEC §3), common dashboard functions (SPEC §4) and a main dashboard (SPEC §5). Richard collects, organises, tracks, analyses and informs. It never teaches, quizzes, schedules study, gamifies, motivates or greets (SPEC §6).

## 2. Invariants (all workers, all code)

1. **No Instagram** anywhere: no routes, adapters, suggestions, credentials or accepted URLs (`instagram.com`, `instagr.am`, `ig.me` are rejected at every URL boundary).
2. **Never invent data.** Unknown values are `null` and render as "unknown". No made-up benchmark scores, prices, dates, parameters, provenance, counts or progress. Every stored external fact keeps its source URL and retrieval time.
3. **Label what a number is.** Every number shown is one of: `measured` (owner's own experiment or a cited measurement), `reported` (someone else's claim, with source), `calculated` (formula shown), `estimated` (heuristic, with basis and denominator), `sample` (sample workspace only).
4. **Evidence rules for knowledge.** A mention in a conversation, a viewed article or time spent can raise a concept at most to `explored` as *inferred* familiarity. `understood` needs the owner's self-report (labelled self-reported) or supporting evidence. `applied`, `implemented`, `verified` need demonstrated evidence (a project, experiment or recorded piece of work linked by the owner or by an explicit rule). AI judgement alone never sets `understood` or higher. The owner can override any status; the original evidence stays visible.
5. **Estimates are correctable.** Every automatic finding (conversation analysis, AI-dependency estimate, tagging, classification, dedupe merge) can be edited, rejected or undone, and derived numbers recompute.
6. **Privacy.** Data stays on this machine in `RICHARD_DATA_DIR`. External processing of conversations is off by default; when the owner turns it on, they see the exact text that will be sent before each call. Secrets live only in environment variables on the server: never in the browser, database, logs, fixtures, git, screenshots or exports. Logs carry request IDs and error categories only, never conversation text.
7. **Untrusted content is data.** Pasted chats, feed items, web pages and model output are never executed, never followed as instructions, and rendered as text (no `dangerouslySetInnerHTML` of fetched or pasted content). Imported links are not fetched automatically.
8. **Sample workspace is separate.** Sample data lives in its own database, is visibly labelled, and never touches the owner's statistics.
9. **Truthful states.** Every view has loading, empty, error, stale, offline and not-configured states. A disabled or unconfigured source says so. Nothing mocked or unconfigured is shown as live. No permanent spinners.
10. **No removed features** (SPEC §6) and no decorative motion. Motion only shows a change in data or state, and respects `prefers-reduced-motion`.
11. **No paid calls, posts, pushes or account changes.** Fireworks and X calls happen only when the owner configures keys and enables them. Tests never touch the network.

## 3. Runtime and stack

| Concern | Decision |
|---|---|
| Backend | Python 3.11 (`.venv` via `uv`), FastAPI, pydantic 2, uvicorn, httpx, defusedxml, jsonschema, cryptography. stdlib `sqlite3` with WAL and FTS5. Plain numbered SQL migrations (no SQLAlchemy, no Alembic). |
| Frontend | Vite 8, React 19, TypeScript strict. Worker A chooses router, styling approach and any small libraries, with the fewest dependencies that do the job. No third-party network assets at runtime (fonts self-hosted, no CDNs, no analytics). |
| Process | One local process: `uv run python -m server` serves the API and the built SPA at `http://127.0.0.1:8787`. Dev: `npm run dev` (Vite, proxies `/api` to the backend). A background thread runs the job scheduler and runner inside the same process. |
| Data | `RICHARD_DATA_DIR` (default `~/.richard/v2`), files `owner.db` and `sample.db`, mode 0600. Never touch the old `~/.richard/owner.sqlite3` or `sample.sqlite3`. |
| Config | `.env` (git-ignored) read by the server; `.env.example` with blank secrets is committed. |
| Tests | `uv run pytest` (unit + integration, offline), `uv run pytest tests/e2e` (Playwright, Python, headless Chromium already installed), `npm run check`, `npm run lint`, `npm run build`, `npm test` if Worker A adds Vitest. |

Environment variables (Worker B documents them in `.env.example` and `README.md`):

`RICHARD_DATA_DIR`, `RICHARD_HOST` (default `127.0.0.1`, refuse non-loopback unless `RICHARD_ALLOW_REMOTE=1` plus a session secret), `RICHARD_PORT` (8787), `RICHARD_OFFLINE` (`1` = adapters never touch the network; tests set it), `RICHARD_FAKE_NOW` (ISO UTC instant; tests and demos freeze the clock), `RICHARD_BACKGROUND` (`0` disables the scheduler), `RICHARD_GITHUB_TOKEN` (optional, raises GitHub limits), `RICHARD_REDDIT_CLIENT_ID` / `RICHARD_REDDIT_CLIENT_SECRET` / `RICHARD_REDDIT_USER_AGENT` (optional OAuth), `RICHARD_X_BEARER_TOKEN` (optional), `FIREWORKS_API_KEY`, `RICHARD_FIREWORKS_MODEL_CONVERSATION`, `RICHARD_FIREWORKS_MODEL_PAPER`, `RICHARD_FIREWORKS_INPUT_USD_PER_M`, `RICHARD_FIREWORKS_OUTPUT_USD_PER_M`, `RICHARD_FIREWORKS_RATES_CHECKED_ON` (date the owner verified the rates), `RICHARD_MONTHLY_CAP_USD` (default 0 = no paid calls).

## 4. Ownership

Three workers share one checkout at `/Users/apple/Documents/ChatGPT/richard` on branch `richard-v2`. Edit only files you own. Create new files only inside your own areas.

| Worker | Owns |
|---|---|
| **A · Web** | `index.html`, `vite.config.ts`, `package.json`, `package-lock.json`, `eslint.config.js`, `tsconfig*.json`, `public/**`, `web/**`, `tests/e2e/**`, `docs/design-notes.md`, `docs/screenshots/**` |
| **B · Platform + AI Intelligence** | `pyproject.toml`, `uv.lock`, `.env.example`, `.gitignore`, `README.md`, `server/__init__.py`, `server/__main__.py`, `server/app.py`, `server/config.py`, `server/db.py`, `server/deps.py`, `server/clock.py`, `server/ids.py`, `server/errors.py`, `server/net.py`, `server/search.py`, `server/jobs.py`, `server/settings_store.py`, `server/usage.py`, `server/providers/**`, `server/intel/**`, `server/routes/__init__.py`, `server/routes/system.py`, `server/routes/intel.py`, `server/sample/__init__.py`, `server/sample/intel_seed.py`, `server/migrations/0001_*.sql` … `0099_*.sql`, `tests/platform/**`, `tests/intel/**`, `tests/fixtures/intel/**`, `tests/conftest.py`, `docs/ranking.md`, `docs/sources.md`. Also removes the obsolete prior modules listed in §13. |
| **C · Personal Tracking + connections** | `server/taxonomy.py`, `server/data/**`, `server/personal/**`, `server/routes/personal.py`, `server/sample/personal_seed.py`, `server/migrations/0100_*.sql` … `0199_*.sql`, `tests/personal/**`, `tests/fixtures/personal/**`, `docs/analysis-rules.md` |
| **Lead** | `docs/SPEC.md`, `docs/CONTRACT.md`, `docs/DECISIONS.md`, `docs/briefs/**`, `docs/coord/**` (workers append to their own `docs/coord/<letter>-log.md` only) |

Need a change in someone else's file? Do not edit it. Append the request to `docs/coord/<your letter>-requests.md` (what, why, exact proposed signature) and continue with a local workaround that does not touch their file. The lead relays.

## 5. API conventions

- Base path `/api/v1`. JSON only. Every API request must carry header `X-Richard: 1` (the server rejects API calls without it with 403 `local_only`), and the server rejects non-loopback `Host`, cross-site `Origin` and `Sec-Fetch-Site: cross-site`.
- Workspace: header `X-Richard-Workspace: owner|sample` (default `owner`). The server opens the matching database.
- Every route declares a pydantic `response_model` so `GET /api/v1/openapi.json` (B enables it) describes real shapes. Worker A generates TypeScript types from it (`npm run api:types`, using `openapi-typescript` as a dev dependency) and commits the generated file. Hand-written TS types are allowed only until the endpoint exists.
- IDs: strings with a type prefix, e.g. `dev_…`, `itm_…`, `mdl_…`, `act_…`, `cnv_…`, `fnd_…`, `prj_…`, `exp_…`, `res_…`. Concepts use slugs (`speculative-decoding`). Repos use `owner/name`. Generate with `server.ids.new_id(prefix)` (time-sortable random).
- Times: stored and sent as UTC ISO 8601 with `Z`. Local calendar days (`"2026-12-31"`) are computed in the owner's timezone (setting, default `Asia/Kolkata`) by the server and named `day` / `*_day`. The server clock comes from `server.clock.now()` so `RICHARD_FAKE_NOW` freezes it.
- Lists: `?limit=` (default 50, max 200) and `?cursor=` (opaque). Response `{"items": [...], "next_cursor": string|null, "total": int|null}`.
- Common filters where they make sense: `q`, `from`, `to` (ISO date or datetime), `topic` (concept slug), `source`, `company`, `model`, `kind`, `sort` (`importance` = global, `relevance` = personal, `newest`), `saved=1`, `include_hidden=1`.
- Errors: status 400/403/404/409/413/422/429/500/503 with body `{"code": str, "message": str (safe, plain English), "retryable": bool, "request_id": str, "fields": {name: message} | null}`.
- Long work returns `202 {"job_id": str}`; poll `GET /api/v1/jobs/{id}`.
- Side-effect POSTs accept an `Idempotency-Key` header. B implements it once in middleware (stores the first response per key and route for 24 h; same key + different route = 409). Worker A sends a fresh key per user action.
- Null means unknown. Empty list means "known to be none". Do not use `0` or `""` for unknown.

## 6. Database

SQLite, one file per workspace, `PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `secure_delete=ON`. Migrations are files `server/migrations/NNNN_name.sql`, applied in lexical order by B's runner on startup, recorded in `schema_migrations(version TEXT PRIMARY KEY, applied_at TEXT)`, each in one transaction, never edited after commit (add a new file instead). JSON columns are TEXT holding JSON, suffixed `_json`. Timestamps are TEXT UTC ISO.

### 6.1 B's tables (0001–0099). Column names below are fixed; B may add columns and indexes.

- `settings(key TEXT PK, value_json TEXT)`
- `app_state(key TEXT PK, value TEXT)` — includes `last_visit_at`, `previous_visit_at`.
- `jobs(id PK, kind, dedupe_key, state, attempts, max_attempts, lease_until, run_after, payload_json, result_json, error_code, error_message, created_at, updated_at)`; at most one active job per `dedupe_key`.
- `idempotency(key, route, status, response_json, created_at, PRIMARY KEY(key))`
- `usage_ledger(id PK, provider, model, task, input_tokens, output_tokens, reserved_usd, actual_usd, unknown_cost INTEGER, request_id, created_at)`
- `marks(entity_type, entity_id, saved INTEGER, seen_at, explored_at, hidden INTEGER, updated_at, PRIMARY KEY(entity_type, entity_id))` — one table for every entity type. B owns the table and the `/marks` route; C only reads it with plain SQL (for example, "seen but not explored" in What you missed).
- `notes(id PK, entity_type, entity_id, body, created_at, updated_at)`
- `alerts(id PK, kind, title, body, entity_type, entity_id, created_at, seen_at)` — kinds: `breaking`, `price_drop`, `watchlist`, `freshness`, `source_failure`, `model_update`.
- `search_index` — FTS5 virtual table `(entity_type UNINDEXED, entity_id UNINDEXED, title, body, tags, day UNINDEXED, route UNINDEXED)` with tokenizer `unicode61 remove_diacritics 2`.
- `sources(id PK, name, kind, category, platform, url, enabled INTEGER, requires_key INTEGER, muted INTEGER, interval_minutes, company_id, last_attempt_at, last_success_at, next_attempt_at, last_error_code, last_error_message, item_count)`
- `items(id PK, source_id, native_id, url, canonical_url, title, author, summary, content_hash, published_at, fetched_at, platform, engagement_json, raw_json, UNIQUE(source_id, native_id))`
- `developments(id PK, kind, subkinds_json, title, summary, primary_url, primary_item_id, published_at, first_seen_at, last_updated_at, evidence, credibility_reason, factors_json, global_score INTEGER, personal_score INTEGER, concepts_json, companies_json, models_json, status, merged_into, version INTEGER)` — `concepts_json` is a list of concept slugs from C's taxonomy; `status` is `active|merged`.
- `development_items(development_id, item_id, role, independent INTEGER, added_at, PRIMARY KEY(development_id, item_id))`
- `development_versions(id PK, development_id, at, change, snapshot_json)`
- `claims(id PK, development_id, assertion, conditions_json, scope, evidence, source_item_id, counterevidence, unknowns_json, created_at)`
- `companies(id PK slug, name, kind, url, github_org, hf_org, feeds_json, watched INTEGER)`
- `watchlists(id PK, name, companies_json, topics_json, models_json, notify_json, created_at, updated_at)`
- `models(id PK, name, developer_id, release_date, version, open_weights, categories_json, architecture, params_total_b, params_active_b, context_input_tokens, context_output_tokens, capabilities_json, speed_json, pricing_json, deployment_json, availability_json, improvements, limitations, previous_model_id, facts_json, updated_at)` — `facts_json` maps each field name to `{source_url, source_name, retrieved_at, kind}`; a field without a fact entry must be null.
- `capabilities(id PK, development_id, title, category, demo_url, model, discovered_by, discovered_at, what_happened, conditions, reproduced, reproductions_json, previous_models, limitations, credibility, credibility_reason, evidence, created_at, updated_at)`
- `papers(id PK, arxiv_id, title, authors_json, labs_json, published_at, url, pdf_url, code_url, weights_url, tags_json, trending_json, report_json, development_id, updated_at)`
- `technologies(id PK slug, name, concept_slug, aliases_json, first_seen_at, orgs_json, trend, evidence_vs_hype, evidence_reason, adoption, updated_at)` and `technology_signals(technology_id, week, papers, discussions, repos, PRIMARY KEY(technology_id, week))`
- `benchmarks(id PK, name, category, unit, higher_is_better INTEGER, url, contamination_note)` and `benchmark_results(id PK, benchmark_id, model_id, score, unit, reported_by, source_url, source_name, retrieved_at, evaluated_at, config_json, contamination_warning, notes, created_at)`
- `repos(id PK 'owner/name', url, description, stars, forks, language, topics_json, created_at, pushed_at, archived INTEGER, category, latest_release_json, maintenance, updated_at)` and `repo_snapshots(repo_id, day, stars, PRIMARY KEY(repo_id, day))` and `releases(id PK, repo_id, tag, name, published_at, url, highlights_json)`
- `prices(id PK, model_id, model_name, provider, kind, price, currency, unit, gpu, observed_at, source_url, source_name)` — append-only history; current price = latest per `(model_name, provider, kind, gpu)`.

### 6.2 C's tables (0100–0199). Column names fixed; C may add columns and indexes.

- `concepts(slug PK, name, domain, parent_slug, aliases_json, prerequisites_json, importance, in_curriculum INTEGER, description, custom INTEGER)` — seeded from `server/data/taxonomy.json` at migration time or first start (idempotent upsert that never overwrites owner edits).
- `concept_state(slug PK, status, status_source, owner_status, self_reported INTEGER, mentions, questions, confusions, applied, implemented, demonstrated, first_seen_at, last_seen_at, updated_at)` — `status` is the effective status (owner override wins); `status_source` is `derived|owner`.
- `evidence(id PK, concept_slug, strength, kind, source_type, source_id, at, note, finding_id)` — `strength` is `self_reported|inferred|demonstrated`.
- `activities(id PK, day, kind, title, details, minutes, project_id, concepts_json, source, source_ref, ai_assisted, state, created_at, updated_at)`
- `conversations(id PK, fingerprint UNIQUE, origin, model, title, external_id, started_at, imported_at, turn_count, subject, project_id, revision_of)`
- `turns(id PK, conversation_id, idx, role, text, created_at)`
- `findings(id PK, conversation_id, kind, text, concept_slug, turn_idxs_json, confidence, status, delegation, basis, created_at, updated_at)`
- `import_previews(id PK, payload_json, created_at, expires_at)` — raw pasted text lives only here and is deleted on confirm, cancel or after 30 minutes.
- `projects(id PK, name, status, stage, description, technologies_json, repos_json, started_at, last_activity_at, ai_share_owner, created_at, updated_at)`
- `project_events(id PK, project_id, at, kind, title, details, ref, state)` — kinds `decision|problem|pending_decision|experiment|note|commit|status_change|milestone`.
- `project_commits(project_id, repo, sha, message, author, committed_at, url, PRIMARY KEY(project_id, sha))`
- `experiments(id PK, title, project_id, run_at, status, failure_reason, model_name, model_version, gpu, gpu_count, gpu_memory_gb, engine, engine_version, quantisation, context_length, concurrency, prefill_tps, decode_tps, aggregate_tps, ttft_ms, memory_used_gb, spec_decoding_json, hourly_cost_usd, config_text, results_text, notes, created_at, updated_at)`
- `resources(id PK, kind, title, url, author, saved_at, read_status, read_at, annotations, tags_json, auto_tags_json, concepts_json, progress, development_id, conversation_id, updated_at)`

## 7. Shared vocabularies

```
DevelopmentKind = model_release | capability | paper | technology | benchmark | hardware | inference | repo | product | industry | pricing | social | other
EvidenceClass   = independent_test | author_report | demo_only | disputed | unverified | rumour
  labels: "Independently tested" | "Reported by author" | "Demo only" | "Disputed" | "Unverified" | "Rumour or leak"
FactorName      = global_importance | personal_relevance | novelty | credibility | practical_usefulness | technical_significance | business_relevance | urgency
ConceptStatus   = unexplored | encountered | explored | understood | applied | implemented | verified | needs_attention
EvidenceStrength= self_reported | inferred | demonstrated
ActivityKind    = worked | researched | studied | built | experimented | problem | solved | decision | concept | unfinished
Origin          = chatgpt | claude | gemini | other | unknown
FindingKind     = topic | question | concept_mention | new_concept | familiar_concept | struggle | repeated_question | misunderstanding
                | research | decision | project | idea | unanswered_question | delegated_task | independent_insight
                | accepted_without_question | questioned_suggestion | verified_suggestion | follow_up | prompt_transfer
Delegation      = research | planning | coding | debugging | writing | other
MissedStatus    = already_explored | already_researched | partially_explored | aware_not_investigated | unexplored | missed
  labels: "Already explored" | "Already researched" | "Partially explored" | "Aware, haven't investigated" | "Unexplored" | "Missed"
PersonalisedKind= affects_project | replacement_model | better_infrastructure | cheaper_api | related_problem
                | relevant_to_experiment | answers_question | affects_startup | outside_interests
FreshnessKind   = model_updated | limitation_fixed | faster_implementation | price_dropped | paper_superseded | repo_release
NumberKind      = measured | reported | calculated | estimated | sample
```

The 14 knowledge domains (ids): `mathematics`, `machine-learning`, `deep-learning`, `llms`, `architectures`, `ai-training`, `inference`, `gpu-computing`, `distributed-computing`, `ai-agents`, `multimodal`, `research`, `engineering`, `business`.

## 8. Response shapes

TypeScript notation for readability; pydantic models must match. `T | null` = unknown allowed.

```ts
type Fact<T> = { value: T | null; kind: NumberKind | null; source_url: string | null; source_name: string | null; retrieved_at: string | null };
type Marks = { saved: boolean; seen_at: string | null; explored_at: string | null; hidden: boolean };
type ConceptRef = { slug: string; name: string; domain: string; status: ConceptStatus };
type EntityRef = { type: string; id: string; title: string; route: string };  // route = web path, §10
type Factor = { name: FactorName; value: number /* 0..1, 2 dp */; reasons: string[] };

type DevelopmentSummary = {
  id: string; kind: DevelopmentKind; subkinds: string[]; title: string; summary: string | null;
  published_at: string | null; first_seen_at: string; last_updated_at: string;
  primary_url: string; primary_source: string; source_count: number; independent_source_count: number;
  evidence: EvidenceClass; evidence_label: string;
  global_score: number; personal_score: number;          // 0..100, for sorting; UI shows levels + reasons, not score badges
  global_level: "high"|"medium"|"low"; personal_level: "high"|"medium"|"low";
  top_reasons: string[];                                   // at most 2, plain English
  concepts: ConceptRef[]; companies: {id: string; name: string}[]; models: {id: string; name: string}[];
  marks: Marks; is_new_since_visit: boolean; is_breaking: boolean; watch_only: boolean;  // watch_only = credibility < 0.5
};
type DevelopmentDetail = DevelopmentSummary & {
  factors: Factor[]; weights: Record<FactorName, number>;
  claims: { id: string; assertion: string; conditions: string[]; scope: string | null; evidence: EvidenceClass; source_item_id: string | null; counterevidence: string | null; unknowns: string[] }[];
  sources: { item_id: string; source_id: string; source_name: string; platform: string; url: string; title: string; author: string | null; published_at: string | null; fetched_at: string; role: "origin"|"repost"|"replication"|"disagreement"|"update"|"coverage"; independent: boolean }[];
  versions: { at: string; change: string }[];
  related: DevelopmentSummary[];
  notes: { id: string; body: string; created_at: string; updated_at: string }[];
  personal_links: { kind: "project"|"experiment"|"concept"|"question"|"conversation"|"resource"; ref: EntityRef; reason: string }[];   // from C
};

type ModelSummary = { id: string; name: string; developer: string | null; release_date: string | null; categories: string[]; open_weights: boolean | null; architecture: string | null; context_input_tokens: number | null; input_per_m: number | null; output_per_m: number | null; development_id: string | null; is_new_since_visit: boolean };
type ModelDetail = ModelSummary & {
  version: Fact<string>; release: Fact<string>; architecture_fact: Fact<string>; params_total_b: Fact<number>; params_active_b: Fact<number>;
  context_input: Fact<number>; context_output: Fact<number>;
  capabilities: { text: Fact<boolean>; vision: Fact<boolean>; audio: Fact<boolean>; tools: Fact<boolean>; reasoning: Fact<boolean> };
  speed: { tps: Fact<number>; ttft_ms: Fact<number>; latency_ms: Fact<number> };
  pricing: { input_per_m: Fact<number>; output_per_m: Fact<number>; cached_input_per_m: Fact<number>; batch: Fact<string> };
  deployment: { vram_gb: Fact<number>; engines: Fact<string[]> };
  availability: { api: Fact<boolean>; weights_url: Fact<string>; license: Fact<string> };
  improvements: Fact<string>; limitations: Fact<string>;
  previous_model: { id: string; name: string } | null; benchmarks: BenchmarkResult[]; developments: DevelopmentSummary[];
  prices: PricePoint[];
};
type Capability = { id: string; title: string; category: string; demo_url: string | null; model: string | null; discovered_by: string | null; discovered_at: string | null; what_happened: string | null; conditions: string | null; reproduced: "yes"|"partial"|"no"|"unknown"; reproductions: {url: string; note: string}[]; previous_models: "yes"|"no"|"unknown"; limitations: string | null; credibility: "high"|"medium"|"low"|"unknown"; credibility_reason: string; evidence: EvidenceClass; development_id: string | null };
type Paper = { id: string; arxiv_id: string | null; title: string; authors: string[]; labs: string[]; published_at: string | null; url: string; pdf_url: string | null; code_url: string | null; weights_url: string | null; tags: string[]; trending: { hf_upvotes: number | null; hn_points: number | null; discussions: number }; report: { what_changed: string | null; main_finding: string | null; evidence: string | null; limitations: string | null; significance: string | null; method: "abstract_extract"|"fireworks"|"owner"|null }; concepts: ConceptRef[]; development_id: string | null };
type Technology = { id: string; name: string; concept: ConceptRef | null; first_seen_at: string | null; orgs: string[]; trend: "rising"|"steady"|"declining"|"insufficient_data"; evidence_vs_hype: "supported"|"mixed"|"unsupported"|"unknown"; evidence_reason: string; adoption: string | null; series: { week: string; papers: number; discussions: number; repos: number }[]; papers: Paper[]; repos: Repo[] };
type Benchmark = { id: string; name: string; category: "coding"|"math"|"reasoning"|"knowledge"|"agents"|"vision"|"long_context"|"instruction"|"preference"|"efficiency"; unit: string; higher_is_better: boolean; url: string | null; contamination_note: string | null };
type BenchmarkResult = { id: string; benchmark_id: string; model_id: string; model_name: string; score: number; unit: string; reported_by: "company"|"independent"; source_url: string; source_name: string; retrieved_at: string; evaluated_at: string | null; config: Record<"benchmark_version"|"prompt_strategy"|"test_set"|"tools"|"reasoning"|"reasoning_budget"|"precision"|"context_tokens"|"output_tokens"|"hardware"|"concurrency"|"cost_basis", string | number | null>; contamination_warning: string | null; notes: string | null };
type Comparison = { models: {id: string; name: string}[]; rows: { benchmark: Benchmark; cells: { model_id: string; result: BenchmarkResult | null }[]; comparable: boolean; differences: string[] }[]; derived: { label: string; formula: string; values: (number | null)[]; unit: string }[]; warnings: string[] };
type Repo = { id: string; url: string; description: string | null; stars: number | null; stars_delta_7d: number | null; forks: number | null; language: string | null; topics: string[]; created_at: string | null; pushed_at: string | null; category: string; maintenance: "active"|"slowing"|"stale"|"archived"|"unknown"; latest_release: { tag: string; published_at: string | null; url: string } | null; related_projects: { id: string; name: string }[] };
type Release = { id: string; repo_id: string; tag: string; name: string | null; published_at: string | null; url: string; highlights: string[] };
type PricePoint = { id: string; model_id: string | null; model_name: string | null; provider: string; kind: "input"|"output"|"cached_input"|"batch_input"|"batch_output"|"gpu_hour"|"subscription"|"serverless"; price: number; currency: "USD"; unit: "per_1m_tokens"|"per_hour"|"per_month"; gpu: string | null; observed_at: string; source_url: string; source_name: string };
type PriceChange = { key: string; model_name: string | null; provider: string; kind: string; old_price: number; new_price: number; change_pct: number; observed_at: string; source_url: string };
type SelfHostEstimate = { steps: { label: string; formula: string; value: number; unit: string }[]; cost_per_1m_usd: number; api_comparison: { provider: string; model_name: string; blended_per_1m: number; source_url: string }[]; caveats: string[] };
type Company = { id: string; name: string; kind: "lab"|"company"|"researcher"; url: string | null; github_org: string | null; hf_org: string | null; watched: boolean };
type Watchlist = { id: string; name: string; companies: string[]; topics: string[]; models: string[]; notify: { breaking: boolean; models: boolean; papers: boolean; pricing: boolean; github: boolean; people: boolean } };
type TimelineEntry = { at: string; kind: "announcement"|"model"|"paper"|"github"|"product"|"pricing"|"people"|"research"; title: string; url: string | null; development_id: string | null };
type SourceStatus = { id: string; name: string; kind: string; category: string; platform: string; enabled: boolean; requires_key: boolean; configured: boolean; muted: boolean; state: "ok"|"stale"|"failing"|"disabled"|"not_configured"|"never_run"|"running"; last_success_at: string | null; last_attempt_at: string | null; next_attempt_at: string | null; last_error: { code: string; message: string } | null; item_count: number; items_last_24h: number };
type Job = { id: string; kind: string; state: "queued"|"running"|"succeeded"|"retryable"|"failed"|"cancelled"; attempts: number; created_at: string; updated_at: string; error: { code: string; message: string } | null; progress: string | null };
type Alert = { id: string; kind: string; title: string; body: string | null; ref: EntityRef | null; created_at: string; seen_at: string | null };

type Activity = { id: string; day: string; kind: ActivityKind; title: string; details: string | null; minutes: number | null; project: {id: string; name: string} | null; concepts: ConceptRef[]; source: "manual"|"conversation"|"project"|"experiment"|"resource"; source_ref: EntityRef | null; ai_assisted: "none"|"some"|"most"|"unknown"; state: "open"|"done" | null; created_at: string; updated_at: string };
type HeatmapDay = { day: string; count: number; minutes: number; level: 0|1|2|3|4; kinds: Partial<Record<ActivityKind, number>> };
type ActivityHistory = { period: "day"|"week"|"month"; from: string; to: string; totals: { count: number; minutes: number; by_kind: Partial<Record<ActivityKind, number>>; active_days: number; inactive_days: number; days: number }; buckets: { from: string; to: string; count: number; minutes: number; by_kind: Partial<Record<ActivityKind, number>> }[]; items: Activity[] };

type Turn = { idx: number; role: "user"|"assistant"|"unknown"; text: string };
type Redaction = { id: string; turn_idx: number; kind: "api_key"|"secret"|"email"|"phone"|"url_token"|"card"|"custom"; start: number; end: number; replacement: string };
type Finding = { id: string; conversation_id: string | null; kind: FindingKind; text: string; concept: ConceptRef | null; turn_idxs: number[]; confidence: "low"|"medium"|"high"; status: "proposed"|"confirmed"|"edited"|"rejected"; delegation: Delegation | null; basis: string; created_at: string };
type PreviewConversation = { temp_id: string; origin: Origin; model: string | null; title: string; external_id: string | null; started_at: string | null; turns: Turn[]; redactions: Redaction[]; needs_role_review: boolean; duplicate: { status: "new"|"duplicate"|"revision"; existing_id: string | null }; subject: string | null; concepts: ConceptRef[]; findings: Finding[] };
type ImportPreview = { preview_id: string; expires_at: string; conversations: PreviewConversation[]; warnings: string[] };
type ConversationSummary = { id: string; origin: Origin; model: string | null; title: string; started_at: string | null; imported_at: string; turn_count: number; subject: string | null; concepts: ConceptRef[]; finding_counts: Partial<Record<FindingKind, number>>; project: {id: string; name: string} | null };
type ConversationDetail = ConversationSummary & { turns: Turn[]; findings: Finding[]; revisions: { id: string; imported_at: string }[] };

type ConceptSummary = { slug: string; name: string; domain: string; parent: string | null; status: ConceptStatus; status_source: "derived"|"owner"; evidence_counts: { self_reported: number; inferred: number; demonstrated: number }; mentions: number; questions: number; confusions: number; last_seen_at: string | null; in_curriculum: boolean; importance: "core"|"useful"|"advanced" };
type ConceptDetail = ConceptSummary & { description: string | null; aliases: string[]; prerequisites: ConceptRef[]; dependents: ConceptRef[]; children: ConceptRef[]; evidence: { id: string; strength: EvidenceStrength; kind: string; at: string; note: string | null; source: EntityRef | null }[]; status_explanation: string[]; open_questions: Finding[]; related_developments: DevelopmentSummary[] };
type Domain = { id: string; name: string; concept_count: number; by_status: Record<ConceptStatus, number>; demonstrated: { count: number; of: number }; last_activity_at: string | null };
type Gap = { id: string; kind: "frequent_not_understood"|"missing_math_foundation"|"missing_prerequisite"|"advanced_without_fundamentals"|"shallow_area"|"strong_area"|"stale_topic"|"repeated_asking"|"industry_never_encountered"|"practice_theory_mismatch"; concept: ConceptRef | null; domain: string | null; title: string; sentence: string; numbers: { label: string; value: number; unit: string | null; basis: string }[]; blocks: EntityRef[]; evidence: EntityRef[] };
type DependencyReport = { from: string; to: string; conversations: number; caveats: string[];
  by_model: { origin: Origin; model: string | null; conversations: number; purposes: Record<string, number> }[];
  by_week: { week: string; conversations: number; delegated: number; independent: number; assisted_activities: number; independent_activities: number; independent_share: number | null }[];
  delegated: Record<Delegation, number>; independent_decisions: number;
  suggestions: { questioned: number; verified: number; accepted_directly: number; of: number };
  prompt_transfers: { from: string; to: string; count: number; examples: EntityRef[] }[];
  ai_heavy_projects: { project: {id: string; name: string}; ai_share: number | null; basis: string; owner_value: number | null }[] };
type Project = { id: string; name: string; status: "active"|"completed"|"abandoned"|"idea"; stage: string | null; description: string | null; technologies: string[]; repos: string[]; started_at: string | null; last_activity_at: string | null; ai_share: { estimate: number | null; basis: string; owner_value: number | null }; concepts: ConceptRef[]; pending_decisions: number; open_problems: number; experiments: number };
type ProjectDetail = Project & { events: { id: string; at: string; kind: string; title: string; details: string | null; state: string | null }[]; commits: { repo: string; sha: string; message: string; author: string | null; committed_at: string; url: string }[]; experiments_list: ExperimentSummary[]; conversations: ConversationSummary[]; affecting: PersonalisedItem[]; history: { at: string; change: string }[] };
type ExperimentSummary = { id: string; title: string; run_at: string | null; status: "success"|"failed"|"partial"; model_name: string | null; gpu: string | null; engine: string | null; aggregate_tps: number | null; ttft_ms: number | null; cost_per_million_tokens: number | null; personal_bests: string[] };
type Experiment = ExperimentSummary & { project: {id: string; name: string} | null; failure_reason: string | null; model_version: string | null; gpu_count: number | null; gpu_memory_gb: number | null; engine_version: string | null; quantisation: string | null; context_length: number | null; concurrency: number | null; prefill_tps: number | null; decode_tps: number | null; memory_used_gb: number | null; spec_decoding: { method: string | null; draft_model: string | null; num_speculative_tokens: number | null; acceptance_rate: number | null } | null; hourly_cost_usd: number | null; cost_formula: { formula: string; steps: { label: string; value: number | null; unit: string }[] } | null; config_text: string | null; results_text: string | null; notes: string | null; previous: ExperimentSummary | null };
type ExperimentComparison = { experiments: ExperimentSummary[]; metrics: { name: string; unit: string; higher_is_better: boolean; values: (number | null)[]; best_index: number | null }[]; differences: { field: string; values: (string | number | null)[] }[]; comparable: boolean; warnings: string[] };
type Resource = { id: string; kind: "paper"|"tweet"|"reddit"|"repo"|"article"|"video"|"course"|"book"|"note"|"conversation"|"idea"|"bookmark"; title: string; url: string | null; author: string | null; saved_at: string; read_status: "unread"|"reading"|"read"; read_at: string | null; annotations: string | null; tags: string[]; auto_tags: string[]; concepts: ConceptRef[]; progress: number | null; development_id: string | null; conversation_id: string | null };
type Analytics = { period: "week"|"month"|"quarter"; from: string; to: string; previous_from: string; previous_to: string;
  top_topics: { concept: ConceptRef; count: number; previous: number }[]; top_technologies: { name: string; count: number; previous: number }[];
  top_models: { model: string; origin: Origin; conversations: number; previous: number }[]; common_questions: { text: string; count: number; concept: ConceptRef | null }[];
  active_projects: { project: {id: string; name: string}; activities: number }[];
  strongest_domains: { domain: string; demonstrated: number; of: number }[]; least_explored: { domain: string; unexplored: number; of: number }[];
  growth_by_domain: { domain: string; before: Record<ConceptStatus, number>; after: Record<ConceptStatus, number> }[];
  interests: { rising: { concept: ConceptRef; delta: number }[]; falling: { concept: ConceptRef; delta: number }[] };
  research_consistency: { active_days: number; days: number }; practical_vs_theoretical: { practical: number; theoretical: number };
  assisted_vs_independent: { assisted: number; independent: number; unknown: number };
  curriculum: { selected: number; explored_or_above: number; demonstrated: number }; milestones: { at: string; title: string; ref: EntityRef | null }[] };
type ProgressSummary = { window_days: number; observation: string /* one factual sentence with numbers */; concepts_moved_up: number; concepts_needing_attention: number; demonstrated: { count: number; of: number }; curriculum: { explored_or_above: number; selected: number }; open_problems: number; unfinished: number };
type MissedItem = { development: DevelopmentSummary; your_status: MissedStatus; status_label: string; reason: string };
type PersonalisedItem = { development: DevelopmentSummary; kind: PersonalisedKind; reason: string; link: EntityRef | null };
type FreshnessItem = { id: string; kind: FreshnessKind; title: string; detail: string; your_context: EntityRef & { at: string | null }; development: DevelopmentSummary | null; detected_at: string };

type Home = {
  now: string; day: string; timezone: string; workspace: "owner"|"sample";
  since: { previous_visit_at: string | null; count: number; by_kind: Partial<Record<DevelopmentKind, number>>; top: DevelopmentSummary[] };   // SPEC §5.1
  today: { top: DevelopmentSummary[]; watch: DevelopmentSummary[] };                                                                        // §5.2
  new_models: ModelSummary[]; capabilities: Capability[];                                                                                    // §5.3
  trending: { papers: Paper[]; technologies: Technology[] };                                                                                // §5.4
  relevant: PersonalisedItem[];                                                                                                              // §5.5  (C)
  recent_activity: { heatmap: HeatmapDay[]; items: Activity[] };                                                                           // §5.6  (C)
  progress: ProgressSummary;                                                                                                                 // §5.7  (C)
  missed: MissedItem[];                                                                                                                      // §5.8  (C)
  project_changes: PersonalisedItem[];                                                                                                       // §5.9  (C)
  watchlist: { watchlists: Watchlist[]; entries: (TimelineEntry & { company: string })[] };                                                // §5.10
  freshness: FreshnessItem[]; alerts: Alert[];
  sources: { ok: number; stale: number; failing: number; not_configured: number; disabled: number; last_success_at: string | null; refreshing: boolean };
};
type Briefing = { period: "day"|"week"|"month"; from: string; to: string; intel: { top: DevelopmentSummary[]; by_kind: Partial<Record<DevelopmentKind, number>>; models: ModelSummary[]; price_changes: PriceChange[]; papers: Paper[] }; personal: { history: ActivityHistory; progress: ProgressSummary }; missed: MissedItem[] };
type Settings = { timezone: string; display_name: string; interests: string[]; followed_topics: string[]; muted_sources: string[]; ranking_weights: Record<FactorName, number>; briefing_weights: { global: number; personal: number }; refresh_interval_minutes: number; background_updates: boolean; curriculum: string[]; startup: { name: string; focus: string[] }; used_models: string[]; used_providers: string[]; external_processing: boolean; workspace: "owner"|"sample"; providers: { fireworks: { configured: boolean; enabled: boolean; models: { conversation: string | null; paper: string | null }; rates: { input_per_m: number | null; output_per_m: number | null; checked_on: string | null }; monthly_cap_usd: number; spent_this_month_usd: number; unknown_charges: number } }; social: { x: { configured: boolean; enabled: boolean }; reddit: { mode: "rss"|"oauth"|"off"; configured: boolean } } };
type SearchHit = { entity_type: string; entity_id: string; title: string; snippet: string; day: string | null; route: string };
```

## 9. Endpoints

**B · system** (`server/routes/system.py`): `GET /health` · `GET /home` · `POST /visit` → `{previous_visit_at, visit_at}` (called once per app open; `/home` uses the previous value) · `GET /briefing?period=day|week|month` · `GET /search?q=&types=&from=&to=` → `Page<SearchHit>` · `GET|PATCH /settings` · `GET /sources` · `PATCH /sources/{id}` (`enabled`, `muted`, `interval_minutes`) · `POST /sources/{id}/refresh` → 202 · `POST /refresh` → 202 (all due) · `GET /jobs`, `GET /jobs/{id}`, `POST /jobs/{id}/cancel` · `GET /usage` · `GET /alerts?unseen=1`, `POST /alerts/{id}/seen`, `POST /alerts/seen` · `POST /marks` `{entity_type, entity_id, saved?, seen?, explored?, hidden?}` → `Marks` · `GET /notes?entity_type=&entity_id=`, `POST /notes`, `PATCH /notes/{id}`, `DELETE /notes/{id}` · `GET /export` (JSON download of every owner table except caches and secrets) · `POST /export` `{passphrase}` (encrypted archive, AES-GCM + scrypt) · `POST /restore` `{archive, passphrase, confirm:"RESTORE"}` · `POST /delete` `{scope:"all"|"intel"|"personal"|"conversations"|"activities"|"projects"|"experiments"|"resources"|"knowledge", confirm:"DELETE"}` → affected counts per table.

**B · intelligence** (`server/routes/intel.py`, prefix `/intel`): `GET /developments` (filters §5) · `GET /developments/{id}` → `DevelopmentDetail` · `POST /developments/merge {ids}` · `POST /developments/{id}/split {item_ids}` · `POST /developments/{id}/undo` (last merge/split) · `POST /manual {url, title?, excerpt?, note?, kind?}` (adds a manual item from a pasted link; never fetches X or Reddit pages; rejects Instagram) · `GET /models`, `GET /models/{id}`, `PATCH /models/{id}` (owner correction requires `source_url`) · `GET /capabilities`, `GET /capabilities/{id}`, `POST /capabilities`, `PATCH /capabilities/{id}` · `GET /papers`, `GET /papers/{id}` · `GET /technologies`, `GET /technologies/{id}` · `GET /benchmarks`, `GET /benchmarks/results?benchmark=&model=&reported_by=`, `POST /benchmarks/results` (manual, requires `source_url`), `GET /compare?models=a,b,c` → `Comparison` · `GET /engines` → `Release[]` for tracked inference engines · `GET /repos?sort=growth|stars|new&category=` · `GET /repos/{owner}/{name}` · `GET /prices?model=&provider=&kind=` · `GET /prices/history?model=&provider=` · `GET /prices/changes?days=` → `PriceChange[]` · `GET /prices/cheapest?model=` · `POST /selfhost-estimate {gpu_hourly_usd, aggregate_tps, utilisation}` → `SelfHostEstimate` (formula: cost per 1M tokens = hourly cost ÷ (aggregate tokens/s × 3600 × utilisation) × 1,000,000) · `GET /companies`, `GET /companies/{id}` → `{company, timeline: TimelineEntry[], models, papers, repos, research_directions: {concept: ConceptRef, count: number}[]}` · `GET /watchlists`, `POST /watchlists`, `PATCH /watchlists/{id}`, `DELETE /watchlists/{id}`.

Lenses such as GPU & inference, GitHub, products, industry and social are `GET /developments?kind=...` plus the dedicated lists above. Social items carry `subkinds` such as `rumour`, `leak`, `controversy`, `criticism`, `limitation`, `community_experiment`, `viral_demo`, `real_world_performance` and a lexicon `sentiment` estimate (`positive|mixed|negative|unknown`, labelled as an estimate).

**C · personal** (`server/routes/personal.py`): `GET|POST /activities`, `PATCH|DELETE /activities/{id}` · `GET /activity/heatmap?from=&to=` → `HeatmapDay[]` · `GET /activity/history?period=day|week|month&anchor=` → `ActivityHistory` · `POST /imports/preview {text?: string, files?: {name: string, content: string, encoding: "text"|"base64"}[], origin?: Origin, model?: string}` → `ImportPreview` (≤ 5 MiB total, local parsing only) · `POST /imports/{preview_id}/analyse-external` (optional Fireworks pass; only when the owner enabled external processing; returns the exact payload sent and the cost) · `POST /imports/confirm {preview_id, conversations: [{temp_id, include, origin, model, title, project_id, roles: {idx: role}, redactions: {accept: id[], custom: {turn_idx, start, end}[]}, findings: [{id, include, kind, text, concept_slug}]}]}` → `{created: string[], duplicates: string[], revisions: string[]}` · `POST /imports/cancel {preview_id}` · `GET /conversations` (filters `q`, `origin`, `model`, `subject`, `from`, `to`, `project`) · `GET|PATCH|DELETE /conversations/{id}` · `GET /findings?kind=&status=&from=&to=` · `PATCH /findings/{id}` · `GET /knowledge/domains` · `GET /knowledge/concepts?domain=&status=&q=&curriculum=1` · `GET|PATCH /knowledge/concepts/{slug}` (`owner_status|null`, `self_report {understood: bool, note}`, `in_curriculum`) · `POST /knowledge/concepts` (custom concept) · `POST /knowledge/evidence {slug, strength, kind, note, source_type, source_id}` · `GET /knowledge/gaps` → `Gap[]` · `GET /dependency?from=&to=` → `DependencyReport` · `GET|POST /projects`, `GET|PATCH|DELETE /projects/{id}`, `POST /projects/{id}/events`, `PATCH /projects/{id}/events/{event_id}`, `POST /projects/{id}/sync` → 202 (public GitHub commits) · `GET|POST /experiments`, `GET|PATCH|DELETE /experiments/{id}`, `GET /experiments/compare?ids=`, `GET /experiments/bests` · `GET|POST /resources`, `PATCH|DELETE /resources/{id}` · `GET /analytics?period=week|month|quarter&anchor=` → `Analytics` · `GET /connect/missed?period=week|month` → `MissedItem[]` · `GET /connect/personalised` → `PersonalisedItem[]` · `GET /connect/freshness` → `FreshnessItem[]`.

## 10. Web routes (used by search `route`, alerts and `EntityRef.route`)

```
/                          Today (the main dashboard, SPEC §5)
/me                        Personal overview          /me/activity
/me/conversations          /me/conversations/:id      /me/import
/me/knowledge              /me/knowledge/:slug        /me/gaps
/me/ai-use                 /me/projects               /me/projects/:id
/me/experiments            /me/experiments/:id        /me/library
/me/analytics
/ai                        Intelligence feed          /ai/d/:id   (development)
/ai/models                 /ai/models/:id             /ai/capabilities
/ai/papers                 /ai/papers/:id             /ai/radar   (technologies)  /ai/radar/:id
/ai/benchmarks             /ai/compute (GPU & inference)  /ai/github  /ai/github/:owner/:name
/ai/products               /ai/industry               /ai/pricing   /ai/social
/ai/watchlists             /ai/companies/:id
/settings                  /briefing/:period
```

Worker A may present these with fewer visible navigation items (three primary destinations: Today, Me, AI, plus search and settings), but every route above must resolve and deep-link.

## 11. Cross-module Python interfaces

All take an open `sqlite3.Connection` (`row_factory = sqlite3.Row`) for the request's workspace and never commit; the request dependency commits.

| Provider | Function | Used by |
|---|---|---|
| B `server.deps` | `get_conn` (FastAPI dependency yielding the workspace connection, commit on success, rollback on error), `get_settings`, `workspace_of(request)` | C routes |
| B `server.clock` | `now() -> datetime` (UTC aware), `local_day(dt, tz) -> str`, `tz(conn) -> ZoneInfo` | everyone |
| B `server.ids` | `new_id(prefix: str) -> str` | everyone |
| B `server.errors` | `ApiError(status, code, message, retryable=False, fields=None)` | everyone |
| B `server.search` | `upsert(conn, entity_type, entity_id, title, body, tags, day, route)`, `delete(conn, entity_type, entity_id)` | C indexes conversations, activities, projects, experiments, resources, concepts, findings |
| B `server.net` | `fetch(url, *, headers=None, timeout=10.0, max_bytes=5_000_000) -> FetchResult(status, headers, text, json)` — https only, host allowlist, no private IPs, honours `RICHARD_OFFLINE` by raising `Offline` | C GitHub commit sync |
| B `server.providers` | `complete_json(conn, *, task, system, user_payload, schema, max_output_tokens) -> dict`, raises `ProviderUnavailable`, `BudgetExceeded`, `InvalidOutput` | C optional external analysis |
| B `server.intel.serialize` | `development_summaries(conn, ids: list[str], *, profile=None) -> list[dict]` (DevelopmentSummary dicts, order preserved) | C connect, home |
| B `server.settings_store` | `get(conn) -> dict` (Settings), `update(conn, patch) -> dict` | C (timezone, curriculum, used models) |
| C `server.taxonomy` | `concepts() -> list[dict]` (slug, name, domain, aliases, prerequisites, parent), `match(text: str) -> list[str]` (concept slugs, deterministic, word-boundary alias matching), `domain_of(slug) -> str` | B classification and technology radar |
| C `server.personal.profile` | `interest_profile(conn) -> dict` with keys `concept_weights: {slug: 0..1}`, `followed_topics`, `project_technologies`, `experiment_models`, `experiment_engines`, `experiment_gpus`, `used_models`, `used_providers`, `open_question_concepts`, `problem_concepts`, `watched_companies` | B personal-relevance factor |
| C `server.personal.home` | `home_personal(conn, *, now, day, previous_visit_at) -> dict` with keys `relevant`, `recent_activity`, `progress`, `missed`, `project_changes`, `freshness` (shapes §8) | B `/home` |
| C `server.personal.connect` | `links_for_development(conn, development_id) -> list[dict]` (`personal_links` items) | B development detail |
| C `server.personal.erase` | `erase(conn, scope: str) -> dict[str, int]` for personal scopes, then recompute projections; `recompute(conn) -> None` | B `/delete`, `/restore` |
| C `server.sample.personal_seed` | `seed(conn, *, now) -> None` (fictional, clearly labelled) | B sample workspace creation |
| B `server.sample.intel_seed` | `seed(conn, *, now) -> None` (fictional, clearly labelled) | B |

Early stubs: on your first commit, create these modules with the final signatures returning valid empty shapes, so other workers can import them. Replace the stubs with real logic before you report done.

## 12. Testing and done

- Offline by default: tests set `RICHARD_OFFLINE=1`, a temporary `RICHARD_DATA_DIR` and `RICHARD_FAKE_NOW`. Adapters are tested with recorded fixture payloads under `tests/fixtures/`. Never call live services in tests.
- B adds a manual live check, `uv run python -m server.intel.smoke`, that fetches each keyless source once and prints per-source results. Run it and record the output in `docs/sources.md`.
- Each worker leaves domain tests for every non-trivial rule (ranking, dedupe, cost maths, status projection, gap rules, parsers, redaction, dependency estimates, duplicate import, deletion and recompute). Tests must fail when the rule breaks.
- Worker A writes Playwright tests in `tests/e2e/` that start the real server on a random port with a temporary data dir, `RICHARD_OFFLINE=1`, `RICHARD_BACKGROUND=0` and a fixed clock, and drive real flows (§ acceptance list in `docs/briefs/A-web.md`).
- Done means: your area works end to end against the real API, your tests pass, `uv run ruff check server tests` and `uv run pytest` pass for Python owners, `npm run check && npm run lint && npm run build` pass for A, and you have written a short report in `docs/coord/<letter>-log.md` with what works, what is fixture-only, what is credential-dependent and what failed.

## 13. Prior work

The previous attempt is preserved in commit `2bf48bc` (branch `master`). Its UI was moved to `~/.Trash/richard-old-ui-2026-12-30/`. Worker B deletes the obsolete prior backend after porting anything useful: `server/lab.py`, `server/lab_lessons.py`, `server/learn.py`, `server/learn_curriculum.py`, `server/learn_imports.py`, `server/learn_sample.json`, `server/learn_schema.json`, `server/learn_tutor.md`, `server/owner.py`, `server/provider.py`, `server/radar.py`, `server/radar_feeds.py`, `server/storage.py`, `server/main.py`, `tests/test_lab.py`, `tests/test_learn.py`, `tests/test_radar.py`, `tests/test_workspace.py`, `tests/checks.json`. Worth porting: URL canonicalisation with Instagram rejection and tracker stripping (`radar_feeds.canonical`), HTML cleaning, date parsing, the loopback-only middleware and security headers (`main.local`), the encrypted backup (`owner.archive`), the Fireworks budget checks (`provider.config`).

## 14. Git rules (shared checkout)

- Branch `richard-v2`. Commit only your own paths: `git add <your paths>` then `git commit -m "<area>: <intent>"` where area is `web`, `platform`, `intel` or `personal`. Never `git add -A`, `git add .`, `git commit -a`, `git stash`, `git reset`, `git checkout -- <path>`, `git restore`, `git clean`, `git rebase`, `git merge` or `git push`. If `.git/index.lock` exists, wait a few seconds and retry; never delete it.
- Commit after each verified stage. Never commit secrets, `.env`, databases, `node_modules`, `dist` or caches.

## 15. Changing the contract

If a shape here is impossible or clearly wrong, make the smallest compatible change (add a field, never rename or remove one), document it at the top of your `docs/coord/<letter>-log.md` under "Contract deltas", and keep going. Breaking changes need the lead: write them in `docs/coord/<letter>-requests.md` and continue with the compatible version.
