# Worker C log (Personal Tracking and connections)

## Contract deltas (additive only)

- `POST /imports/{preview_id}/analyse-external` takes `?dry_run=1` (nothing sent) and an optional
  body `{conversations: [...]}` with the same redaction and include choices as confirm. `payload`
  is the full request body; in a dry run `cost_usd` is the maximum cost.
- `POST /findings {conversation_id, kind, text, concept_slug?, turn_idxs?}` → `Finding` (201).
- `FindingChoice.turn_idxs` (optional). A choice with an unknown id plus `kind` and `text` adds an
  owner finding.
- `Resource.read_history: {at, status}[]`.
- `ConceptSummary.prerequisite_slugs: string[]`.
- `Gap.caveats: string[]`.
- `GET /knowledge/concepts` accepts `limit` up to 500 (there are 234 concepts).
- `DELETE` endpoints return `{deleted, affected: {table: count}}`.
- `GET /experiments/bests` returns `{metric, unit, higher_is_better, group, value, runs,
  experiment}[]`. `GET /knowledge/domains` returns a plain array.
- List filters beyond §5: `state` (activities), `read_status`, `tag` (resources), `subject`,
  `project` (conversations).
- Extra columns in 0100 and tables `import_results` (ids only, for repeat confirms) and
  `resource_reads`.
- New modules `server/personal/jobs.py` (job `purge_import_preview`; `project_sync`).
- Settings `curriculum`: when non-empty it is the selected curriculum; when empty the
  per-concept flags are.

## What works (2026-12-31)

- Every C endpoint in CONTRACT §9 has real logic. No stubs remain.
- Import: ChatGPT, Claude, Gemini Takeout (JSON and HTML), generic JSON, Markdown and pasted
  text; redaction with accept, undo and add; duplicates and revisions; 30-minute expiry.
- Analysis, knowledge status, gaps, AI dependency, activities and heatmap, projects and GitHub
  commit sync, experiments, library, analytics, missed, personalised, freshness, development
  links, `/home` and briefing halves, interest profile, erase and recompute, sample record.
- Taxonomy: 234 concepts in 14 domains; every SPEC §2.4 technology is matched.

## Measured

- `uv run ruff check server tests`: passes.
- `uv run pytest tests/personal`: 314 passed. `uv run pytest tests --ignore=tests/e2e`: 492
  passed at the time of the run (includes B's tests). Browser tests are A's and were not run.
- Largest import (4.9 MiB, 700 conversations, synthetic): preview 15 s with a 15 MiB response,
  confirm 1.4 s, one later write (full knowledge recompute) 0.25 s. 100 conversations: 1.8 s.
- Live server on 8795 and 8796 with the sample workspace: personal and connection endpoints
  answered and the log had no errors. Both servers stopped.

## Fixture-only and credential-dependent

- **Fixture-only:** the export parsers were built from published descriptions of the formats and
  tested on made-up files. No real export of the owner's has been read.
- **Fixture-only:** GitHub commit sync was tested against a mock transport; no live call.
- **Credential-dependent:** the external analysis pass was tested with a fake provider; no paid
  call was made. `RICHARD_GITHUB_TOKEN` is optional.

## Rules and known limits

Full rules: `docs/analysis-rules.md`.

- Wording rules are English only and will miss unusual phrasing.
- Claude's web-copy label "Claude responded:" is weakly sourced.
- Longest alias wins: "LLM inference" counts for inference, not also for large language models.
- No first-person claims are read from messages over 2,500 characters.
- Commit sync keeps the newest 50 commits per repository per sync, by every author. Commit
  messages count only as inferred evidence.
- Knowledge is rebuilt in full on each write.
- Gemini Takeout has no threads, so prompts are grouped by day and replies may be missing.

## Known defects

- A's concept pickers request 200 of 234 concepts (C-requests, reply 3).
- If you undo a false-positive redaction, the turn keeps the value but finding and title text
  derived from it stays redacted.
- Deleting an imported conversation's automatic activity is permanent; re-confirming is not
  possible without pasting again.

## Round 2 (2026-12-31)

- `new_concept` now needs an AI explanation or your "what is X?" (docs/analysis-rules.md).
- Full export upload, index and batch preview (below). Migration 0101, tables `import_uploads`,
  `import_upload_items`; `import_previews.upload_id`.
- B-requests 1 to 3 done: replay workaround removed; staging tables are `import_*`; one freshness
  entry per model, price subject and provider, concept, and problem.
- Privacy Portal ChatGPT exports put a ZIP inside the ZIP. That is refused with a message asking
  the owner to unzip once.
- Known limits: indexing runs inside the upload request (a 17 MB file over HTTP took 0.2 s); a
  batch of 50 conversations analyses in about 2 s. No real export of the owner's has been read.

## For Worker A: upload, index, batch preview

All routes are under `/api/v1` and need `X-Richard: 1` (and `X-Richard-Workspace` as usual).

```ts
type IndexedConversation = {
  key: string; title: string;                  // "Untitled conversation" when the export has no title
  started_at: string | null; updated_at: string | null; model: string | null; turn_count: number;
  duplicate: { status: "new" | "duplicate" | "revision"; existing_id: string | null };
  state: "pending" | "imported" | "skipped";
};
type ImportIndex = {
  index_id: string; expires_at: string; file_name: string;
  origin: "chatgpt" | "claude" | "gemini" | "other" | "unknown";
  total: number; new: number; duplicates: number; revisions: number;   // whole file, as indexed
  matched: number;                              // rows matching the filters
  next_cursor: string | null;
  conversations: IndexedConversation[];         // newest first, 50 per page
  warnings: string[];
};
type BatchPreviewRequest = {
  keys?: string[] | null;                       // omitted: every pending conversation
  from?: string | null; to?: string | null;     // local days, on started_at
  skip_duplicates?: boolean;                    // default true
};
type BatchPreview = ImportPreview & {           // conversations[].key is set
  index_id: string;
  matched: number;                              // after skipping duplicates
  remaining: number;                            // matched minus those in this preview
  skipped_duplicates: number;
  index_closed: boolean;                        // true: nothing is left, the file is gone
};
```

| Request | Body | Response |
|---|---|---|
| `POST /imports/upload?name=<file name>` | the raw file, `Content-Type: application/octet-stream` (not JSON, not multipart) | 200 `ImportIndex`; 413 `too_large`; 422 `invalid` with a message to show |
| `GET /imports/index/{index_id}?q=&from=&to=&status=&limit=&cursor=` | none | `ImportIndex`; 404 once expired, cancelled or finished. `status` is `new`, `duplicate` or `revision` |
| `POST /imports/index/{index_id}/preview` | `BatchPreviewRequest` (`{}` for the next batch) | `BatchPreview`, at most 50, oldest first; 404 as above |
| `POST /imports/index/{index_id}/cancel` | none | `{cancelled: boolean}`; deletes the file and its batch previews |

Then use the existing `POST /imports/confirm` and `POST /imports/cancel` with `preview_id`.
In confirm, `include: false` marks that conversation skipped; one left out of `conversations`
stays pending. When nothing is pending the file is deleted, so the next index call is a 404:
treat that as finished. Cancelling a batch preview keeps the upload. An empty batch
(`conversations: []`) means nothing matched. Each index call resets the 30 minutes.

## Round 3 (2026-12-31): gaps no longer read missing records as not knowing

- Missing foundations and "not understood" need positive trouble; a shallow area needs 5
  discussions or 2 applied records on 2 days; applied work puts prerequisites and parents in use;
  school-level basics are marked `basic` and never assumed missing (docs/analysis-rules.md §5).
- Stale topics need other records since, skip what recent work stands on, and read "Nothing
  recorded about X for N days". Practice/theory mismatch needs 20+ imported conversations.
- Experiments that record memory used now count as using GPU memory.
- **For A:** each gap has `caveats` (same text on every item, empty once 20+ conversations are
  imported). Show it once above the list. An empty list carries none.
- "How does X work in <a setup>?" is not trouble; a bare "how does X work?" is.
- `uv run pytest tests/personal`: 332 passed.

## Round 4 (2026-12-31)

- B-request 5 done: `DevelopmentSummary.sentiment` (default `unknown`).
- `server/personal/analysis.py` reformatted; no logic change.
- The progress sentence (Today and briefing) names the levels reached, lowest first: "…20 concepts
  moved up a level: 8 to encountered, 10 to explored, 2 to applied." One level reads "…moved up a
  level, to explored." The day briefing now says "In the last day", not "In the last 1 days".
- `moved_up_by_level` was not added: `ProgressSummary` is declared in B's `server/intel/shapes.py`,
  which would drop the field. `concepts_moved_up` is unchanged.
