# Lead integration run

The lead (who wrote no product code) ran this check on 2026-12-31, around 04:30 IST, on branch `richard-v2` after the last worker commit (`a4e9a1b`).

## How it was run

- **Build and server:** the production build (`npm run build`) served by `.venv/bin/python -m server` on `127.0.0.1:8787`.
- **Data:** a fresh scratch data dir (`RICHARD_DATA_DIR`), so `~/.richard/v2` was not touched. No keys and no `.env`.
- **Sources:** a real refresh of the public sources that need no key. X, Reddit, GitHub (token) and Fireworks stayed off.
- **Browser:** headless Chromium through Playwright, at 1440×900 and 390×844 (phone). Accessibility was checked with axe-core (`axe_playwright_python`).
- **Scripts:** the lead's scripts lived in the session's scratch folder and are not part of the app. The repeatable suites are `tests/` (offline) and `tests/e2e/` (browser).

## Results

| Check | Result |
|---|---|
| Offline suite `uv run pytest tests --ignore=tests/e2e` | 603 passed |
| Browser suite `uv run pytest tests/e2e` | 51 passed, 2 skipped (the skips are the screenshot captures, run separately) |
| `npm run check`, `npm run lint`, `npm run build` | pass |
| `uv run ruff check server tests`, `ruff format --check server tests` | pass |
| Integration run below | 16 of 16 |
| Worker B fix checks below | 10 of 10, and 12 of 12 for the visit counts |

**Integration run (16 of 16 passed)**

| Flow | Result |
|---|---|
| Today opens on an empty workspace before any refresh | pass, 0.1 s |
| Live refresh of the keyless sources | pass in 41 s. 36 sources ok, 3 need setup, 1 disabled (Instagram), 1 never run. 0 failing. 708 developments. |
| Press `n`, log an activity, see it on Today | pass |
| Paste a conversation, review it, save it; the fake API key is redacted | pass |
| `/`, `/ai` and `/me` at 390 px have no sideways scroll | pass (scrollWidth 390) |
| A live development opens at `/ai/d/…` | pass |
| axe on `/`, `/ai` and `/me` at 1440 and 390: no serious or critical issues | pass (6 of 6) |
| Activities, conversations and developments survive a restart | pass, (5, 1, 708) before and after |
| Refresh in offline mode (`RICHARD_OFFLINE=1`) ends cleanly and keeps the data | pass |
| Browser console errors | none |

**Checks on worker B's fixes, on the same data**

| Check | Result |
|---|---|
| A first visit is flagged as one | pass |
| First-visit counts are not zero above a full list | pass: 187 developments |
| The counts by kind add up to the total | pass |
| Each Today count equals the list it opens (`new_since_visit=1`), in total and by kind | pass: 187 = 187 on a first visit; 12 = 12 in the sample workspace |
| The same on a later visit, after a live refresh | pass: 246 = 246, and every kind equal (175 papers, 48 social and so on). Clicking the count opens `/ai?new_since_visit=1`, which states the same total. |
| The Poincaré and Birch–Swinnerton-Dyer stories each appear once on Capabilities | pass |
| "What happened" never repeats the title | pass (0 repeats; empty on 12 of 19, where no source says more than the headline) |
| Every failing or stale source gives a reason | pass. A forced refresh in offline mode shows "Richard is in offline mode, so nothing was fetched." |
| The sample workspace shows a community model ("Finch 3B (sample)") | pass |

## Screenshots

These come from the live run. The worker screenshots in `docs/screenshots/` use the sample data with a fixed clock.

| File | Shows |
|---|---|
| `01-today-empty-{1440,390}.png` | Today before the first refresh |
| `02-import-review-1440.png` | Reviewing a pasted conversation before it is saved |
| `03-conversation-1440.png` | The saved conversation with its findings |
| `04-today-{1440,390}.png`, `04-today-full-1440.png` | Today after the live refresh, on a first visit |
| `05-ai-feed-{1440,390}.png` | The AI feed |
| `06-capabilities-1440.png` | Extraordinary capabilities |
| `07-models-1440.png` | Models, lab releases first |
| `08-me-{1440,390}.png` | Your record |
| `09-knowledge-1440.png`, `10-gaps-1440.png` | Knowledge map and gaps |
| `11-settings-1440.png` | Settings and sources |
| `12-development-1440.png` | One development in detail |
| `13-today-later-visit-1440.png`, `14-feed-new-since-visit-1440.png` | A later visit, and the feed that its count opens |

## Not verified here

- Sending text to Fireworks (only the dry-run preview was checked), and live X and Reddit: these need keys or tokens.
- GitHub commit sync and splitting a development in the live data.
- Safari and Firefox (Chromium only).
- A real ChatGPT or Claude export, and a file near the 512 MiB cap.
