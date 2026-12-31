# Worker A log (web)

## Contract deltas

None to server shapes: Worker A changed no server file. The web relies on additive routes and fields that B and C added (`?dry_run=1`, `POST /findings`, `read_history`, `can_undo`, `credibility_reason`, `sentiment` on the detail).

`npm run api:types` fetches the schema with `curl` first, because the server requires `X-Richard: 1` on `openapi.json` and `openapi-typescript` cannot send it.

## 2026-12-31 · Final report

### Results (last run, commit `ee8ba2c`)

| Command | Result |
|---|---|
| `npm run check` | pass |
| `npm run lint` | pass |
| `npm run build` | pass (JS about 130 kB gzipped, one bundle) |
| `uv run pytest tests/e2e` | 35 passed, 2 skipped (the screenshot captures) |
| `RICHARD_SCREENSHOTS=1 uv run pytest tests/e2e/test_screenshots.py` | 2 passed |

The 35: 23 acceptance flows (brief section 5, items 1 to 15, plus every route at 1440 and 360 px, 200% zoom, 1,000 entries, server failure and stale data), 8 write flows (`test_edits.py`), 4 axe runs (390 and 1440 px, light and dark, no serious or critical violations).

### What works

Every route in CONTRACT section 10 renders against the real API. Today (ledger spread with gutter connectors and the SPEC section 5 sections), all Me views, all AI views, search (⌘K, Ctrl K, `/`), capture (`n`), alerts, briefings, settings with export, restore and scoped deletion, the sample workspace switch, light and night-desk themes, phone layout. The Vite dev server on 5180 reads and writes through the proxy to 8790.

### Waiting on others (details in `A-requests.md`)

| Waiting on | What | Effect today |
|---|---|---|
| C | `POST /imports/upload` and `/imports/index/{id}/preview` (D13) are not declared by the server | The screen has no full-export upload. Paste and files up to 5 MiB work. |
| C | `prerequisites` on `ConceptSummary` (optional) | The prerequisite-order view reads one concept per request and is offered for up to 60 concepts (one domain). |
| C | `basis` text numbers messages from 0 | "Why" lines disagree by one with the turn numbers on screen. |
| B | `sentiment` on `DevelopmentSummary` (optional) | Sentiment shows on a development's page, not in the Social list. |

### Not verified

- Live sources: all runs are offline, so AI views were only seen with sample data and empty workspaces.
- "Send to Fireworks" was never pressed. Only the dry run was exercised, with a made-up key.
- "Sync from GitHub" (needs the network) and splitting sources out of a development have no browser test.
- Chromium only. Safari and Firefox were not tried.

### Known limits

- An import preview lives in memory by design: reloading the page loses it and you paste again.
- Experiment comparison is `/me/experiments?compare=a,b`, not a route of its own.
- The AI feed puts evidence and importance in a second column above 992 px wide.

### Screenshots

`docs/screenshots/{today,today-empty,today-night,ai-feed,development,me,import-preview,knowledge,experiments,settings}-{1440,390}.png`. Each is the whole page, so most are taller than 900 or 844 px.

## 2026-12-31 · Round 2 (lead review)

| Command | Result |
|---|---|
| `npm run check`, `npm run lint`, `npm run build` | pass |
| `uv run pytest tests/e2e` | 43 passed, 2 skipped (the screenshot captures) |
| `RICHARD_SCREENSHOTS=1 uv run pytest tests/e2e/test_screenshots.py` | 2 passed |

Done:

- `npm run dev` and `api:types` default to port 8787; `RICHARD_API` overrides it.
- The highlighter marks new headlines only in feeds (and new models in the full model list). Today marks none.
- Settings: followed topics are picked by concept name; X queries are one per line (blank lines ignored), with the cost of a refresh.
- Full export (D13): upload with progress, searchable and date-filtered index, selection or next-50 batches, review, skip, cancel. Long batches start folded.
- Community uploads have their own filter on Models (default: lab releases) and a quiet label. Benchmark credits sit under the comparison, the results table and chart, and a model's benchmarks.
- X spending block, per-provider usage, the `blocked` source state and source reasons.
- Phone feed: only the sort control stays above the list.
- "4 sources ok, 1 failing, 3 need setup"; the heatmap names its date range and keeps its legend on one line.
- Gap caveats in plain text, once when every gap shares them. Prerequisite order uses `prerequisite_slugs`.
- LaTeX and unicode formulas are kept exactly, are not mistaken for secrets and wrap inside their turn.

Notes:

- "16 concepts moved up" becomes 18 only after a development is marked seen, which is a write. Reads, restarts and `POST /visit` leave it at 16. Today screenshots now come from a fresh data directory per theme.
- Community labels and Epoch credits are tested by adding the two fields to real responses: the sample workspace has neither.
- No real ChatGPT, Claude or Gemini export has been uploaded; the tests use a made-up ChatGPT file.

Still gated:

- `sentiment` on `DevelopmentSummary` (B, not landed): it shows on a development's page only.

## 2026-12-31 · Round 3

| Command | Result |
|---|---|
| `npm run check`, `npm run lint`, `npm run build` | pass |
| `uv run ruff format --check tests/e2e`, `uv run ruff check tests/e2e` | pass |
| `uv run pytest tests/e2e` | 46 passed, 2 skipped (the screenshot captures) |

Done:

- Masthead count links (developments, models, papers) open the feed from `since.window_from`. A first visit adds "Counts since …, the last 36 hours / 3 days", worked out from the server's times.
- Capability entries show only stated fields, then one "Not stated: …" line. "Could earlier models do it?" always shows.
- Social entries in the Social lens and the feed show "Sentiment (estimate): …" when the server has one.
- Also fixed: Today's left column said "No developments today" while the same developments sat under Watch.
- `RICHARD_SCREENSHOTS` also takes a comma list of names, so only some screenshots are redrawn.

Open:

- Later visits: the counts and the linked feed can differ (A-requests 7).
- The feed's "From" date box shows the UTC day, one early for a start between 00:00 and 05:30 IST. The filter itself uses the exact instant.
- Sentiment is tested by setting it on a real response: the sample's one social item is unscored and pasted links are not scored.

## 2026-12-31 · Round 4

| Command | Result |
|---|---|
| `npm run check`, `npm run lint`, `npm run build` | pass |
| `uv run ruff format --check tests/e2e`, `uv run ruff check tests/e2e` | pass |
| `uv run pytest tests/e2e` | 51 passed, 2 skipped (the screenshot captures) |

Done:

- The feed's date boxes show the owner's day; the URL keeps the exact instant. The timezone comes from Settings, also on a deep link.
- Source roles are capitalised on Capabilities and in a development's history.
- Every masthead count, price changes included, opens `/ai?new_since_visit=1[&kind=…]`. The feed names that filter and lets you remove it.
- On a first visit nothing is highlighted or called new, although the server flags it. The app records the visit on any route, not only Today, before views fetch.
- Also fixed: each server time is read once. A page left open overnight kept yesterday as "today" after any re-render, which would have dated a logged activity wrongly.

Open:

- A-requests 8: bare `from` / `to` dates are read as UTC days by the server.
- Under a frozen clock only, a page opened directly counts "ago" from the real clock until Today has loaded, so the feed screenshots and Today's disagree on ages.
