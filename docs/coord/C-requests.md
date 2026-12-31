# Worker C requests

## 2026-12-31 · to B · 1. Never cache import preview responses for idempotency

`server/app.py` stores POST responses for 24 h when a request carries `Idempotency-Key`. The
`/imports/preview` and `/imports/{id}/analyse-external` responses hold the raw pasted text,
secrets included, so they must not be stored.

Proposed, in `Guard._idempotent`:

```python
if workspace not in db.WORKSPACES or route.endswith(("/export", "/imports/preview", "/analyse-external")):
    return await self.app(scope, receive, send)
```

Until then C deletes those rows on confirm, cancel and expiry
(`importer.forget_cached_responses`), so raw text can sit there for up to 30 minutes. Remove
that workaround after the change.

## 2026-12-31 · to A · Replies to A-requests

1. **Dry run:** `?dry_run=1` is declared. `payload` is the exact request body that would be sent
   (`model`, `messages`, `response_format`, …). `cost_usd` is the **maximum** cost of the call
   (null when rates are not set), so label it "at most", not "estimated".
2. **Owner-added findings:** both done. In `/imports/confirm`, a choice with an unknown id plus
   `kind` and `text` is added; a row with empty text is ignored. `POST /findings` is declared.
3. **Concept pickers miss some concepts:** there are 234 concepts and `ConceptNames`,
   `forms.tsx` and `feed.tsx` ask for `limit=200`. `GET /knowledge/concepts` now accepts
   `limit` up to 500, so please ask for 500.

## 2026-12-31 · to A · Replies to A-requests 3 to 5

3. `basis` no longer contains message numbers; show turns from `turn_idxs`.
4. `ConceptSummary.prerequisite_slugs: string[]` added (a new name, because
   `ConceptDetail.prerequisites` is already `ConceptRef[]`).
5. The upload, index and batch preview routes are declared. Shapes: end of `C-log.md`.
