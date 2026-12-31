# Richard

A private dashboard that runs on your own computer. It does two things:

1. **Personal Tracking**: what you worked on, studied, built and asked AI, and what your record shows
   you know.
2. **AI Intelligence**: what is happening in AI (models, capabilities, papers, engines, GPUs,
   benchmarks, prices, repositories, companies), ranked by how much it matters in general and to you.

It collects, organises, tracks, analyses and informs. It does not teach or quiz. It has no accounts,
no cloud service and no analytics.

## Requirements

- macOS or Linux
- Python 3.11 with [uv](https://docs.astral.sh/uv/)
- Node.js 20 or newer, to build the web app

## Install and start

```sh
uv sync
npm install
npm run build && uv run python -m server
```

Open `http://127.0.0.1:8787`. With no configuration at all, Richard reads the keyless public
sources and keeps all data on this machine.

For development, run `uv run python -m server` and, in a second terminal, `npm run dev`.

## Using Richard

### Today

The first screen. It shows what arrived in AI since you last opened Richard, today's most important
developments, new models and capabilities, trending papers and technologies, what touches your work,
your recent activity and progress, what you missed, and your watchlist. Claims with weak evidence
(rumours, demos, disputed results) are listed separately from the rest. "Refresh sources" reads all
due sources now.

### Capture

Press **n** (or the Capture button) to record something: an activity, a pasted conversation, an
experiment, a link or a project. **⌘K** or **Ctrl K** (or **/**) searches everything.

### Importing your AI conversations

Paste one or several ChatGPT, Claude, Gemini or other conversations, or drop export files (up to
5 MiB together). Separate pasted conversations with a line of `=====`. You then see a preview: who
said what, secrets and personal details marked for redaction, duplicates, and what Richard found
(questions, decisions, struggles, delegated tasks and so on). Nothing is stored until you confirm,
and you can edit or reject any finding. The server also accepts a full ChatGPT, Claude or Gemini
export file up to 512 MiB and previews it in batches; if your Import screen has no upload control
for that yet, use paste or smaller files. The text parsers were tested on made-up files, so check the
preview of your first real export.

### Personal views

**Me** holds your activity calendar, conversations, knowledge by concept (each with the evidence
behind its status), gaps, how much you lean on AI, projects, experiments, library and analytics.
Richard's estimates are labelled as estimates and you can correct them.

### The AI feed

**AI** lists developments. Filter by topic, company, kind or date and sort by importance, relevance
to you or newest. Opening one shows its sources and their roles (original, repost, reproduction,
dispute), the narrow claim and what is unknown, and the eight ranking factors with reasons. You can
save, hide, mark as seen or explored, add a note, and split or merge duplicates. Separate views cover
models, capabilities, papers, the technology radar, benchmarks, GPUs and engines, GitHub, products,
industry, pricing, social discussion and watchlists. Paste any public link to add it by hand.

### Settings

Your interests, followed topics, startup focus, the models and providers you use, ranking weights,
sources (on, off, muted, last success), spending, the sample workspace, export, restore and deletion.
**Briefing** pages summarise a day, week or month.

To look around without your own data, switch to the **sample workspace** in Settings. Everything
in it is fictional, labelled "[Sample]", stored in a separate database and never counted in your
statistics. It never fetches anything.

## Integration status

| Integration | State | Notes |
|---|---|---|
| arXiv, Hugging Face (daily papers, models) | live, keyless | [arXiv API terms](https://info.arxiv.org/help/api/tou.html) |
| OpenRouter model and provider listing | live, keyless | labelled "OpenRouter listing" |
| GitHub releases and repositories | live, keyless; a token raises the limit | |
| Company and researcher feeds | live, keyless | |
| Hacker News (stories and capability searches) | live, keyless | |
| Epoch AI benchmarks | live, keyless | CC BY 4.0; original reporters credited |
| Azure GPU prices | live, keyless | [public price API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) |
| GitHub token | credential-dependent | optional |
| X | credential-dependent, paid, off; tested with a fake transport only | $0.005 per post read ([X pricing](https://docs.x.com/x-api/getting-started/pricing), checked 2026-12-31) |
| Reddit | credential-dependent; tested with a fixture only | see below |
| Fireworks analysis | credential-dependent, paid, off; tested with a fake transport only | [pricing](https://docs.fireworks.ai/serverless/pricing) |
| GitHub commit sync for your projects, conversation export parsers | tested with fixtures only | |
| YouTube channel feed | disabled | YouTube's [robots.txt](https://www.youtube.com/robots.txt) disallows fetching feeds |
| OpenReview | disabled | its [API needs an account](https://docs.openreview.net/getting-started/using-the-api) |
| Anthropic, DeepSeek, LMSYS, Meta AI blogs | no usable feed | covered through GitHub, Hugging Face and Hacker News |
| Instagram | excluded everywhere | |

**Reddit.** Reddit [announced on 30 September 2026](https://ppc.land/reddit-to-halt-public-data-api-access-in-march-2027-as-14-000-apps-register/)
that RSS feeds end on 13 November 2026, that no new API apps are accepted after 31 October 2026 and
that public API access ends in March 2027. A new Reddit app can therefore no longer be created.
**Pasting a Reddit link is the permitted route** (Richard does not fetch the page). The OAuth
variables help only if you already have an approved app.

`docs/sources.md` records each source, its terms note and the last live check. Check them yourself
at any time with `uv run python -m server.intel.smoke` (throwaway database; paid sources skipped).

## Setting up `.env`

Every setting is optional.

1. `cp .env.example .env` (the file is git-ignored).
2. Fill in only what you need. Keep the file to yourself: `chmod 600 .env`.
3. Restart Richard. Settings shows what is configured and what is still missing.

Secrets are read by the server only. They never reach the browser, the database, logs or exports.

| Variable | Default | What it does |
|---|---|---|
| `RICHARD_DATA_DIR` | `~/.richard/v2` | where `owner.db` and `sample.db` live (file mode 0600) |
| `RICHARD_HOST` / `RICHARD_PORT` | `127.0.0.1` / `8787` | where the server listens |
| `RICHARD_ALLOW_REMOTE` and `RICHARD_SESSION_SECRET` | off | both are needed to listen beyond localhost |
| `RICHARD_OFFLINE` | off | `1` = never touch the network |
| `RICHARD_BACKGROUND` | on | `0` = no scheduled refresh (manual refresh still works) |
| `RICHARD_FAKE_NOW` | unset | freeze the clock (tests and demos) |
| `RICHARD_GITHUB_TOKEN` | unset | GitHub limits: 60 → 5,000 requests an hour |
| `RICHARD_REDDIT_CLIENT_ID`, `_CLIENT_SECRET`, `_USER_AGENT` | unset | Reddit through OAuth |
| `RICHARD_X_BEARER_TOKEN`, `RICHARD_X_USD_PER_POST_READ`, `RICHARD_X_RATES_CHECKED_ON`, `RICHARD_X_MONTHLY_CAP_USD` | unset, cap 0 | X through its official, paid API |
| `FIREWORKS_API_KEY`, `RICHARD_FIREWORKS_MODEL_CONVERSATION`, `_MODEL_PAPER`, `_INPUT_USD_PER_M`, `_OUTPUT_USD_PER_M`, `_RATES_CHECKED_ON`, `RICHARD_MONTHLY_CAP_USD` | unset, cap 0 | optional model analysis |

**Remote access** is off for a reason: Richard holds private notes. If you turn it on, every request
needs the session secret as an HTTP Basic password. The server speaks plain HTTP, so put it behind
an SSH tunnel or a TLS proxy; do not expose it directly.

### GitHub token

Create a fine-grained token with **no repository permissions** (public read only) and set
`RICHARD_GITHUB_TOKEN`. Without it Richard works within GitHub's 60 requests an hour, which other
programs on your network share.

### X (paid)

X bills every post its API returns. Richard sends nothing until **all four** are set:

```sh
RICHARD_X_BEARER_TOKEN=...            # from the X developer console
RICHARD_X_USD_PER_POST_READ=0.005     # copy the current price from X's pricing page
RICHARD_X_RATES_CHECKED_ON=2026-12-31 # the day you checked it; refused after 31 days
RICHARD_X_MONTHLY_CAP_USD=2           # 0 (the default) means X never runs
```

Then turn the X source on in Settings (it is off by default). One refresh runs three searches of at
most 10 posts each: a topic search and two covering the 33 accounts you listed in your earlier
[Agent-Richard](https://github.com/prakashdole/Agent-Richard) repository (`config/sources.yaml`).

```
most one refresh can cost = 3 searches × 10 posts × $0.005 = $0.15
a daily refresh for 30 days, at most             = 30 × $0.15 = $4.50
```

Before each refresh Richard reserves the maximum and refuses if it would pass your cap; afterwards it
records the posts actually returned. Each refresh asks only for posts newer than the last one seen,
so quiet days cost less. A call whose charge is unknown stays counted and is not retried. Change the
searches with the `x_queries` setting (the first three are used). Pasted X links are free and are
never fetched.

### Fireworks (paid)

Off unless **all** of these are true: the API key, a model id, both per-million-token prices, the
date you checked them (within 90 days), a monthly cap above 0, and "external processing" switched
on in Settings. Richard does not know prices by itself: copy them from
[Fireworks' pricing page](https://docs.fireworks.ai/serverless/pricing) yourself. Before each call it
reserves the worst-case cost and refuses if that would pass your cap; it shows you the exact text
before sending; it never retries a call whose charge is unknown. Rankings, classification and
conversation analysis work fully without it.

## Data, backup and deletion

Everything is in `RICHARD_DATA_DIR`. Older data from the previous Richard (`~/.richard/*.sqlite3`)
is left untouched.

- **Export**: Settings → Export downloads JSON of your records and settings. It holds no secrets.
  That file is not encrypted.
- **Encrypted backup**: the same content, encrypted with a passphrase of at least 12 characters
  (AES-256-GCM, scrypt). There is no recovery if you lose the passphrase.
- **Restore**: replaces the current workspace with a backup in one transaction. Your spending
  ledger is merged, not rolled back, and external processing comes back off.
- **Delete**: by scope (intelligence, personal, conversations, activities, projects, experiments,
  library, knowledge or everything), after you type DELETE. It reports how many rows went. The
  spending ledger (X and Fireworks) is kept so that deleting cannot reset a cap.

Fetched pages and pasted chats are treated as untrusted data: shown as text, never run or followed.

## Tests

```sh
uv run ruff check server tests
uv run pytest tests --ignore=tests/e2e   # offline; never touches the network
uv run pytest tests/e2e                  # browser tests (build the web app first)
npm run check && npm run lint && npm run build
```

`uv run python -m server --openapi` prints the API schema. More: `docs/SPEC.md`,
`docs/CONTRACT.md`, `docs/ranking.md`, `docs/analysis-rules.md`, `docs/sources.md`,
`docs/design-notes.md`.
