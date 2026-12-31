# Brief A · Web experience (design, every screen, browser tests)

You are Worker A. You design and build the whole Richard web app: the main dashboard, every Personal and Intelligence view, search, capture, settings, states, motion, accessibility, responsive layouts and the Playwright suite. The previous dashboard was rejected as poor; it is gone (in the Trash). Start from zero. The owner asked for **minimal, but including everything**, and gave full creative freedom.

Read first, in order: `docs/SPEC.md` (the product), `docs/CONTRACT.md` (shapes, routes, ownership, git rules), `docs/DECISIONS.md`. You own the files listed for A in CONTRACT §4. Python files belong to Workers B and C: never edit them. Their API grows while you work; read `GET /api/v1/openapi.json` from a running server as the source of truth.

## 1. Design research with Frontend Inspo MCP (mandatory, before you fix the visual direction)

The server is `frontend-inspo-mcp` 0.3.0 (npm). If your tool list has its tools (`list_sources`, `search_all`, `search_resources`, `get_resource`, `get_code`), use them. If not, call it over stdio, one batch per shell command, for example:

```sh
cd "$KIROCREW_SCRATCH" && ( printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"worker-a","version":"1"}}}' \
 '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_all","arguments":{"query":"data table","perSource":5}}}' ; sleep 40 ) \
 | npx -y frontend-inspo-mcp 2>/dev/null > a-search.jsonl
```

Then parse `a-search.jsonl` with a short Python one-liner and print only ids, titles, sources and licences. Replies can be large: never print whole replies into your context.

The lead already ran a first pass. Raw replies are in `$KIROCREW_SCRATCH/inspo/` (`refero-linear.json`, `refero-superhuman.json`, `refero-ramp.json`, `shadcn-command.json`, `magicui-number-ticker.json`, `rb-activityribbon.json`, `rb-chapterrail.json`, `canvasui-heatmap.json`, `wm-library-dashboard.json`, `wm-agndex-dashboard.json`). Three directions were compared:

| Direction | Reference (Frontend Inspo id) | What it offers Richard | Risk |
|---|---|---|---|
| Precision instrument | refero `90ce5883-bb24-4466-93f7-801cd617b0d1` (Linear) | Dark, hairline 0.5–1 px borders, tight tracking, one accent used as a "flashlight", mono for IDs and shortcuts | Can feel cold; dark-only is tiring for an hour of reading |
| Editorial dashboard | refero `418b374a-be64-44f0-b17e-1d45308c7e62` (Superhuman) | Warm parchment canvas, light-weight large headings, colour only as punctuation | Their photography and floating glass cards do not fit; do not copy |
| Editorial finance desk | refero `b38702a0-75ab-474c-9106-00b624535825` (Ramp) | Near-monochrome publication, flat hairline-bordered surfaces, a single highlighter accent that appears only where something changed | Highlighter must stay rare to keep meaning |

Component references worth inspecting (check licence and read the code before borrowing any of it): shadcn `command` (MIT, command palette pattern), Magic UI `number-ticker` (MIT, a count that animates only when its value changes), React Bits `ActivityRibbon-TS-CSS` and Canvas UI `heatmap-reveal-react` (MIT, activity density), React Bits `ChapterRail-TS-CSS` (MIT, timeline navigation), Watermelon `dashboards/library-dashboard` and `dashboards/agndex-dashboard` (licence unclear: inspiration only).

Do your own further research too: at least tables, filters, timelines, sparklines, empty states, keyboard-first lists, a command palette, a capture sheet, a heatmap and a diff/comparison table. Record every resource you actually used in `docs/design-notes.md`: source and id, link, what you took, what you changed, licence and attribution. Never claim inspiration you did not retrieve. A reference is not permission to copy a site or a brand.

## 2. Starting direction (yours to refine or overturn with a stated reason)

**"The ledger."** Richard is a two-sided ledger: what happened in AI on one side, what you did on the other, and the gutter between them shows how they connect. That relationship is what SPEC §3 says makes Richard more than a news reader, so make it the visual centre.

- **Today (`/`)** reads like a briefing page, not a grid of equal cards.
  - A one-line typographic masthead instead of a greeting: "Since Tue 29 Dec, 21:40 · 23 developments · 4 models · 6 papers · 2 price changes · 3 touch your work". Each count is a link into the filtered view. Beside it: source health ("11 of 13 sources ok · refreshed 14 min ago") and a refresh control.
  - The spread: left column "In AI" (today's top developments, credible first, then a clearly labelled "Watch" row for notable but weak claims); right column "In your work" (recent activity with a compact heatmap strip, the progress observation sentence, open problems, unfinished work). The gutter draws the real links from `relevant` and `project_changes` (and `personal_links`) as thin connectors. Focusing either end highlights the pair and shows the reason sentence. On phones, the gutter becomes an inline "Connects to …" line under each development.
  - Below the spread, compact typographic sections for the rest of SPEC §5: new models (a dense table with unknowns shown as "—" plus an accessible "unknown" label) and extraordinary capabilities; trending papers and technologies (trend word plus a tiny factual sparkline of weekly counts); "What you missed" as the SPEC §3.1 two-column table (Development | Your status); changes affecting your projects; freshness ("A model you evaluated was updated"); your watchlist timeline. Each section has one "see all" link. Nothing else is needed on the page.
- **Visual language.** Flat surfaces, a warm paper canvas and ink text, hairline rules that separate ledger entries (structural, not decorative), one highlighter accent reserved for "new since your last visit" and for values that just changed, plus quiet evidence colours that always come with a text label. A "night desk" dark theme that follows the system setting, with a manual switch. At most two type families plus one monospace for numbers, IDs, dates and shortcuts, each with a strict role. Tabular numerals everywhere numbers line up. Self-host fonts (Inter, Manrope and Newsreader packages are already installed; you may change them).
- **Navigation.** Three destinations: Today, Me, AI. Plus search (`⌘K` / `Ctrl K` / `/`), alerts, settings and a visible "Sample" badge when the sample workspace is active. Inside Me and AI, one quiet lens row (scrollable on phones) or a lens menu. Every route in CONTRACT §10 must resolve and deep-link. Back navigation restores scroll position and filters.
- **Capture.** One global capture control (`n`) opening a sheet: Log activity, Paste conversation(s) or drop export files, Add experiment, Save link or resource, Add project. Never read the clipboard without a user gesture.
- **Motion** only for data: a one-time highlighter sweep on items new since your last visit, a number that ticks when a refresh changes it, a connector that draws once when a link first appears, list reorder on sort. Nothing loops. `prefers-reduced-motion` removes all of it.

Banned (owner's taste and SPEC §6): glassmorphism, glows, gradient text, decorative lines or blobs, rows of identical stat cards, decorative or fake charts, emoji icons, filler copy, greetings, motivational lines, streaks, badges, completion rings or percentages without denominators, score badges on cards, a sidebar with twenty items, anything resembling a tutor, quiz, flashcard, lesson or timer.

## 3. Every view to build (data from CONTRACT §8–§10)

- **Today** as above, from `GET /home` (call `POST /visit` once per app open, before `/home`). Fast: render the shell instantly, then the data; target a useful page in under 2 seconds.
- **Me overview** `/me`: this week in numbers with denominators, heatmap (365 days, GitHub style, keyboard-focusable days with an accessible table equivalent), recent activity, open problems and unfinished items, gaps summary, AI-use summary, active projects.
- **Activity** `/me/activity`: log, edit, delete; filters; day, week and month history; productive and inactive days; time by kind.
- **Conversations** `/me/conversations` (+ detail) and **Import** `/me/import`: paste one or many conversations or drop export files; preview with editable roles per turn, highlighted redactions (accept, undo, add custom), duplicate and revision flags, proposed findings grouped by kind with turn references; edit, reject or add findings; confirm. Detail view shows your words and the AI's words distinctly, findings beside the turns they cite, filters by model, subject and date, full-text search, editing of wrong findings. The optional external-analysis button appears only when enabled in settings and shows the exact payload and cost before sending.
- **Knowledge** `/me/knowledge` (+ `/me/knowledge/:slug`): 14 domains, concepts by status with denominators; a prerequisite view and an accessible list; concept detail separates self-reported, inferred and demonstrated evidence, shows the rule trace, prerequisites and dependents with their statuses, open questions, related developments; owner override and self-report controls. No quizzes.
- **Gaps** `/me/gaps`: each gap as a plain sentence with its numbers and their basis, what it blocks, and links to evidence. Richard points out the gap; it does not teach.
- **AI use** `/me/ai-use`: dependency report with denominators and caveats; per model and purpose; delegated research, planning, coding, debugging; questioned, verified and accepted suggestions; prompt transfers; AI-heavy projects; independent share over time; every estimate correctable through its findings.
- **Projects** (+ detail), **Experiments** (+ detail, compare, personal bests, cost-per-million formula with steps), **Library** (resources by kind, read status, annotations, tags), **Analytics** (week, month, quarter comparisons; every chart has a table equivalent and labels).
- **AI feed** `/ai`: developments with filters (date range, kind, topic, source, company, model, evidence), sort (importance = global, relevance = personal, newest), saved and hidden toggles, keyboard triage (`j`/`k` move, `Enter` open, `s` save, `e` explored, `x` seen, `h` hide). Distinguish global from personal importance clearly (two levels with reasons, not score badges).
- **Development detail** `/ai/d/:id`: original evidence, sources with roles (origin, repost, replication, disagreement, update), evidence label, claims with conditions and unknowns, versions, factor breakdown with reasons, related developments, personal links, notes; actions save, seen, explored, hide, mute source, add to library, merge or split, undo.
- **Models** (+ detail with facts and their sources, unknowns visible), **Capabilities**, **Papers** (+ report), **Radar** (technologies: trend, first seen, organisations, papers and repos, evidence versus hype), **Benchmarks** (comparison matrix with incomparable cells and configuration differences flagged, company versus independent, contamination warnings, derived per-dollar and per-second values with formulas), **Compute** (GPU and inference developments plus engine releases), **GitHub**, **Products**, **Industry**, **Pricing** (current prices, history, changes, cheapest provider, self-host estimate form), **Social** (platform, labels such as rumour and leak, sentiment marked as an estimate), **Watchlists** and **Company** timelines.
- **Briefing** `/briefing/day|week|month` and **Settings** `/settings`: profile, interests, followed topics, curriculum selection, startup focus, used models and providers, ranking weights, sources with state, last success, next attempt, enable, mute and refresh, background updates, provider health, usage and spending cap, external processing switch, sample workspace switch, export (JSON and encrypted), restore, scoped deletion with typed confirmation.
- **Search / command palette**: universal search over `GET /search`, grouped by type, plus actions and navigation.

Every view needs loading, empty, error (with request ID and retry), stale, offline and not-configured states. Empty states say how data arrives, in one plain sentence. Test long titles, missing images, no history, a failing source, 1,000 items, 360 px wide screens and 200% zoom. No whole-page sideways scrolling: wide tables sit in labelled scroll areas.

## 4. Engineering

- Scaffold `vite.config.ts` (dev proxy `/api` → `http://127.0.0.1:8790`), `index.html`, `web/src/**`. Always send `X-Richard: 1`, the workspace header and an `Idempotency-Key` on side-effect POSTs. Never put secrets in the browser.
- Add `npm run api:types` (openapi-typescript against a running server) and commit the generated types. Use them everywhere.
- For your own manual runs use backend port 8790 and Vite port 5180 with data in `$KIROCREW_SCRATCH/a-data` (`RICHARD_DATA_DIR=$KIROCREW_SCRATCH/a-data RICHARD_PORT=8790 uv run python -m server`). Never use 8787. Stop servers you start when done.
- Production: `npm run build` writes `dist/`, which the FastAPI app serves with an `index.html` fallback for client routes.
- Keep dependencies few and justified in `docs/design-notes.md`.

## 5. Playwright acceptance (in `tests/e2e/`, Python, run with `uv run pytest tests/e2e`)

A fixture starts the real server on a free port with a temporary data dir, `RICHARD_OFFLINE=1`, `RICHARD_BACKGROUND=0` and `RICHARD_FAKE_NOW`, serving the built `dist/`. Cover at least:

1. Empty owner workspace, no keys, offline: Today renders truthful empty and not-configured states within 2 s; no invented data; no credential wall.
2. Sample workspace switch: labelled banner, populated views, switch back, owner numbers unchanged.
3. Log an activity from capture: appears on Today and in the heatmap; still there after a server restart (same data dir).
4. Paste the conversation in `tests/fixtures/personal/` (ask nothing; if C has not added one yet, use your own fixture with a learner misunderstanding, a delegated coding task and a fake API key): roles shown, key redacted, findings proposed; edit a role and a finding; confirm; paste again → duplicate, no second conversation.
5. Concept detail: inferred status after import; self-report "understood" shows as self-reported; evidence groups are separate.
6. Experiment: create with hourly cost and aggregate throughput → cost per million with visible formula; compare two experiments → differences and warnings.
7. AI feed in sample workspace: filter, sort by each mode, open detail, save, mark explored, hide, mute a source; detail shows sources with roles, evidence label, factor reasons.
8. Model detail shows unknown fields as unknown; benchmark comparison flags incomparable rows.
9. Pricing self-host estimate shows its steps.
10. Watchlist creation appears on Today.
11. `⌘K` search finds a conversation and a development and navigates with the keyboard.
12. Settings: an unconfigured source reads "Not configured"; refresh while offline ends in a truthful failing state without a stuck spinner; JSON export downloads; scoped deletion requires the typed confirmation.
13. Keyboard-only path Today → development → back restores scroll and filters; visible focus throughout.
14. 390 × 844: Today and the capture sheet work with no horizontal page scroll.
15. Reduced motion: no transitions or animations run.

Run axe (`axe-playwright-python` is installed) on the main routes at 390 and 1440 widths and fix serious violations.

## 6. Order of work and stop condition

1. Research (§1), then write the direction, tokens and type scale into `docs/design-notes.md`. Commit.
2. App shell, tokens, typography, navigation, command palette, capture sheet, API client, states. Commit.
3. Today against `/home` (empty states first, then real data from the sample workspace when B and C provide it). Commit.
4. Me views. Commit per group. 5. AI views. Commit per group. 6. Settings and briefing. Commit.
7. Playwright suite, axe, screenshots of Today (empty owner and sample), AI feed, development detail, Me overview, import preview, knowledge, experiments and settings at 1440 × 900 and 390 × 844 into `docs/screenshots/`. Look at every screenshot yourself and fix what looks weak, then re-shoot.
8. `npm run check && npm run lint && npm run build && uv run pytest tests/e2e` all pass. Write `docs/coord/A-log.md`: what works, what is waiting on B or C (exact endpoint and field), contract deltas, known defects.

If an endpoint you need does not exist yet, build the view with its real states, note it in `docs/coord/A-requests.md`, and move on; come back once it exists. Stop when §6.8 holds or when only items blocked on other workers remain; then report precisely.
