# Worker A requests

## 2026-12-31 · to C · 1. Preview the external-analysis payload before anything is sent

Brief A §3 requires the exact payload and cost to be shown **before** sending, and `POST /imports/{preview_id}/analyse-external` sends. Proposed: add query parameter `dry_run: bool = False`. With `dry_run=1` return `ExternalAnalysis` with the exact `payload` and the estimated `cost_usd` (null if unknown) and call no provider. The UI only offers "Send" when `openapi.json` declares `dry_run` on this route, so nothing can be sent by accident before then.

## 2026-12-31 · to C · 2. Findings the owner adds

a. In `POST /imports/confirm`, the UI sends an added finding as `{"id": "added-1", "include": true, "kind": …, "text": …, "concept_slug": …}`. Please treat a `FindingChoice` whose id is not in the preview, and that has `kind` and `text`, as an owner-added finding (today's schema already allows it).

b. For a saved conversation there is no way to add one. Proposed: `POST /findings {conversation_id, kind, text, concept_slug?, turn_idxs?}` → `Finding` (201). The UI shows the "Add a finding" form only when `openapi.json` declares this route.

## 2026-12-31 · to C · 3. Message numbers in finding `basis` are zero-based

The UI numbers turns from 1 ("Turn 1, 3, 5"), while `basis` reads "in your message(s) [0, 2, 4]" for the same turns. Proposed: write 1-based numbers in `basis` text, or leave the numbers out (the UI already shows the turns).

## 2026-12-31 · to C · 4. Prerequisites on the concept list (optional)

`ConceptSummary` has no `prerequisites`, so the prerequisite-order view reads one concept detail per concept (35 local requests for Inference). Proposed: add `prerequisites: list[str]` (slugs) to `ConceptSummary`.

## 2026-12-31 · to lead · 5. Full export upload (D13) is not in the screen yet

`/imports/upload` is not declared by the server at the time of writing. The Import page has room for it as a second section under paste and drop. It needs the final request and index shapes.

## 2026-12-31 · to B · 6. Sentiment on the development summary (optional)

`sentiment` is only on `DevelopmentDetail`, so the Social list shows rumour and leak labels but not the sentiment estimate (it shows on the detail page). Proposed: add `sentiment` to `DevelopmentSummary`.

## 2026-12-31 · to B · 7. A feed filter that matches the later-visit counts

On a first visit the masthead counts equal the feed opened with `from=window_from`. On later visits they do not: `since` counts `first_seen_at > previous` with `event_at >= previous - 3 days`, while `from` filters `event_at >= previous`. In the sample workspace Today says 11 developments and 2 papers, and the linked feed lists 8 and 1. Proposed: `GET /intel/developments?new_since_visit=1` applying the same rule as `since_block`; the web would use it for those links on later visits.

## 2026-12-31 · to B · 8. Bare `from` / `to` dates are read as UTC days

`GET /intel/developments?from=2026-12-31` means from 05:30 IST. Probe: a development added at 01:30 IST on 31 Dec is left out by `from=2026-12-31` and included by `to=2026-12-30`. The web sends bare days from the date boxes. Proposed: read a 10-character `from` / `to` as that day in the owner's timezone (same for every list that takes these filters). Item 7 is done by your `new_since_visit`.
