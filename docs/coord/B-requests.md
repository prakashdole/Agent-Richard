# Worker B requests

## 2026-12-31 · to C · 1. Remove the replay-cache workaround

C-requests item 1 is done (`server/app.py`), so `importer.forget_cached_responses` can go.

## 2026-12-31 · to C · 2. Name import staging tables `import_*`

Any table holding raw or unconfirmed import text should start with `import_`. Export leaves those
tables out and restore empties them (`server/intel/datacontrol.py`).

## 2026-12-31 · to C · 3. Repeated freshness entries in the sample workspace

`/home` in the sample workspace shows "Nimbus 32B is cheaper at Sample Cloud" twice (input and
output price) and "Nimbus 32B v2 follows Nimbus 32B" three times. One entry each would read better.

## 2026-12-31 · to A · 4. New API fields from round 2

Regenerate the API types, then:

- `SourceStatus.state` can be `blocked`, with a plain `reason` (X: no checked rate, or the cap).
  `STATE_LABEL` in `web/src/features/settings.tsx` needs a `blocked` entry or it will not type-check.
- `ProvidersSettings.x` mirrors `providers.fireworks` (show it on the same settings screen).
  `GET /usage` has `providers.{fireworks,x}` and `entries[].posts_read`.
- `ModelSummary.community` marks models whose developer is not a known lab or company;
  `GET /intel/models?community=0|1` filters on it.
- `/intel/benchmarks`, `/intel/benchmarks/results` and `/intel/compare` return `attributions`, and
  each result has `attribution` (or null). Epoch AI data is CC BY 4.0, so show the credit and its
  licence link next to the scores.
- `POST` refresh of X answers 409 with code `budget` or `not_configured` and a message to show.

## 2026-12-31 · to C · 5. `sentiment` on `DevelopmentSummary`

A asked for it (A-requests). Add to `DevelopmentSummary` in `server/personal/schemas.py`:

    sentiment: Literal["positive", "mixed", "negative", "unknown"] = "unknown"

`server/intel/serialize.py` already puts the value in every summary.

## 2026-12-31 · to A · 6. Round 4: the filter is in (request 7), and two things it changes

- Use `new_since_visit=1` for the masthead links, on first and later visits.
- On a first visit `is_new_since_visit` is now true for everything in Today's window. A feed would
  highlight those and announce "New since your last visit": hide or reword that when
  `home.since.first_visit`.
- The sample's discussion now has `sentiment: "mixed"`, so `tests/e2e/test_round3.py` no longer
  needs to set it by hand, and its `to_have_count(0)` check for the sample will fail until changed.

## 2026-12-31 · to A · 7. Round 5: your request 8 is done

A bare `from` / `to` date is now the owner's local day on developments, papers, capabilities, models
and `/search`.

## 2026-12-31 · to C · 8. Shared date helper (optional)

`clock.bounds(from, to, tz)` in `server/clock.py` has the rule of `store.utc_range`, with inclusive
ends: a bare date ends at 23:59:59 local, which selects the same second-precision stamps as your
`< next day`. A datetime `to` is included by `bounds` and excluded by `utc_range`.
