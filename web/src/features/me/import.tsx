// Import preview: nothing is stored until you confirm roles, redactions and findings.
import { useRef, useState } from "react";
import { post } from "../../lib/api";
import { fmtDateTime, fmtUsd, plural, words } from "../../lib/format";
import { useDeclares } from "../../lib/openapi";
import { invalidate, useApi } from "../../lib/query";
import { Link, navigate, useFilters } from "../../lib/router";
import type { BatchPreview, ConfirmResult, ExternalAnalysis, Finding, FindingKind, ImportPreview, Origin, Page as List, PreviewConversation, Project, Redaction, Settings, Turn } from "../../lib/types";
import { ErrorNote, Field, FormError, Page, Section, toast, useAction } from "../../ui/ui";
import { originLabel } from "./conversations";
import { IndexView, UploadForm } from "./exports";
import { ConceptNames, FINDING_KINDS, findingName } from "./findings";
import { ImportForm, refreshPersonal, setPreview, usePreview } from "./forms";

type Span = { turn_idx: number; start: number; end: number };
type FindingEdit = { id: string; include: boolean; kind: FindingKind; text: string; concept_slug: string; turn_idxs: number[]; basis: string; confidence: string };
type Choice = {
  include: boolean;
  origin: Origin;
  model: string;
  title: string;
  project_id: string;
  roles: Record<number, Turn["role"]>;
  kept: string[]; // suggested redactions the owner undid
  custom: Span[];
  findings: FindingEdit[];
};

const CONCEPT_LISTS: FindingKind[] = ["topic", "concept_mention", "new_concept", "familiar_concept"];

function FindingRow({ f, update }: { f: FindingEdit; update: (id: string, change: Partial<FindingEdit>) => void }) {
  return (
    <div className="finding-row">
      <input type="checkbox" checked={f.include} aria-label={`Keep finding: ${f.text}`} onChange={(e) => update(f.id, { include: e.target.checked })} />
      {/* A row you just added takes focus, so it scrolls into view among the proposed ones. */}
      <input aria-label="Finding text" autoFocus={f.id.startsWith("added-") && !f.text} value={f.text} maxLength={1000} onChange={(e) => update(f.id, { text: e.target.value })} />
      <select aria-label="Finding kind" value={f.kind} onChange={(e) => update(f.id, { kind: e.target.value as FindingKind })}>
        {FINDING_KINDS.map((k) => (
          <option key={k} value={k}>
            {findingName(k)}
          </option>
        ))}
      </select>
      <input aria-label="Concept" placeholder="concept" list="concept-slugs" value={f.concept_slug} onChange={(e) => update(f.id, { concept_slug: e.target.value })} />
      <small className="muted">
        {f.turn_idxs.length > 0 && `Turn ${f.turn_idxs.map((i) => i + 1).join(", ")}. `}
        {f.basis}
      </small>
    </div>
  );
}

const initial = (c: PreviewConversation): Choice => ({
  include: c.duplicate.status !== "duplicate",
  origin: c.origin,
  model: c.model ?? "",
  title: c.title,
  project_id: "",
  roles: Object.fromEntries(c.turns.map((t) => [t.idx, t.role])),
  kept: [],
  custom: [],
  findings: c.findings.map((f: Finding) => ({ id: f.id, include: true, kind: f.kind, text: f.text, concept_slug: f.concept?.slug ?? "", turn_idxs: f.turn_idxs, basis: f.basis, confidence: f.confidence })),
});

/** A batch from a full export also says which upload it came from. */
const batchOf = (preview: ImportPreview) => ("index_id" in preview ? (preview as BatchPreview) : null);

export function Import() {
  const preview = usePreview();
  const [filters] = useFilters();
  const index = filters.get("index");
  if (preview) return <Review key={preview.preview_id} preview={preview} />;
  if (index) return <IndexView key={index} id={index} />;
  return (
    <Page title="Import conversations" meta="ChatGPT, Claude, Gemini or any other AI. Parsed on this machine." narrow>
      <Section title="Paste or drop a few conversations">
        <ImportForm onPreview={() => window.scrollTo(0, 0)} />
      </Section>
      <Section title="Full export">
        <p>A whole ChatGPT, Claude or Gemini export: list everything in it, then import in batches.</p>
        <UploadForm />
      </Section>
    </Page>
  );
}

function Review({ preview }: { preview: ImportPreview }) {
  const batch = batchOf(preview);
  const [choices, setChoices] = useState<Record<string, Choice>>(() => Object.fromEntries(preview.conversations.map((c) => [c.temp_id, initial(c)])));
  const action = useAction();
  const projects = useApi<List<Project>>("/projects", { limit: 200 });
  const chosen = preview.conversations.filter((c) => choices[c.temp_id].include);
  const set = (id: string, change: Partial<Choice>) => setChoices((all) => ({ ...all, [id]: { ...all[id], ...change } }));

  /** The owner's choices, in the shape confirm and the external pass both take. */
  const chosenValues = () =>
    preview.conversations.map((c) => {
      const x = choices[c.temp_id];
      return {
        temp_id: c.temp_id,
        include: x.include,
        origin: x.origin,
        model: x.model.trim() || null,
        title: x.title.trim() || c.title,
        project_id: x.project_id || null,
        roles: x.roles,
        redactions: { accept: c.redactions.filter((r) => !x.kept.includes(r.id)).map((r) => r.id), custom: x.custom },
        findings: x.findings.map((f) => ({ id: f.id, include: f.include, kind: f.kind, text: f.text, concept_slug: f.concept_slug || null })),
      };
    });
  // Findings from an external pass join the ones already under review; your edits stay.
  const addFindings = (next: ImportPreview) =>
    setChoices((all) =>
      Object.fromEntries(
        Object.entries(all).map(([id, x]) => {
          const known = new Set(x.findings.map((f) => f.id));
          const fresh = next.conversations.find((c) => c.temp_id === id);
          return [id, fresh ? { ...x, findings: [...x.findings, ...initial(fresh).findings.filter((f) => !known.has(f.id))] } : x];
        }),
      ),
    );

  const confirm = async () => {
    const result = await action.run(() => post<ConfirmResult>("/imports/confirm", { preview_id: preview.preview_id, conversations: chosenValues() }));
    if (!result) return;
    setPreview(null);
    refreshPersonal();
    invalidate("/imports");
    const parts = [
      result.created.length && `${plural(result.created.length, "conversation")} saved`,
      result.revisions.length && `${plural(result.revisions.length, "revision")} saved`,
      result.duplicates.length && `${plural(result.duplicates.length, "duplicate")} skipped`,
    ].filter(Boolean);
    toast(`${parts.join(", ") || "Nothing was saved"}.`);
    // Back to the upload for the next batch; it says so itself when nothing is left.
    if (batch) return navigate(`/me/import?index=${batch.index_id}`);
    const saved = [...result.created, ...result.revisions];
    navigate(saved.length === 1 ? `/me/conversations/${saved[0]}` : "/me/conversations");
  };
  const cancel = async () => {
    await action.run(() => post("/imports/cancel", { preview_id: preview.preview_id }));
    setPreview(null);
    if (batch) navigate(`/me/import?index=${batch.index_id}`);
  };

  return (
    <Page title="Review before saving" meta={`${plural(preview.conversations.length, "conversation")} found. This preview expires ${fmtDateTime(preview.expires_at)}.`}>
      <ConceptNames />
      {batch && (
        <p className="observation">
          {plural(batch.remaining, "more conversation")} waiting after this batch
          {batch.skipped_duplicates > 0 && `, ${plural(batch.skipped_duplicates, "already imported one")} left out`}. Unticked conversations are marked skipped and not offered again for this upload.
        </p>
      )}
      {preview.warnings.map((w) => (
        <p key={w} className="banner">
          {w}
        </p>
      ))}
      {preview.conversations.map((c) => (
        <Card key={c.temp_id} c={c} choice={choices[c.temp_id]} set={(change) => set(c.temp_id, change)} projects={projects.data?.items ?? []} fold={preview.conversations.length > 3} />
      ))}
      <External previewId={preview.preview_id} choices={chosenValues} onResult={addFindings} />
      <FormError error={action.error} />
      <div className="confirm-bar">
        <span>
          {chosen.length} of {preview.conversations.length} selected
        </span>
        <span className="grow" />
        <button type="button" className="btn" onClick={() => void cancel()} disabled={action.busy}>
          {batch ? "Back without saving" : "Discard"}
        </button>
        <button type="button" className="btn btn-primary" onClick={() => void confirm()} disabled={action.busy || (!chosen.length && !batch)}>
          {batch && !chosen.length ? `Skip all ${preview.conversations.length}` : `Save ${plural(chosen.length, "conversation")}`}
        </button>
      </div>
    </Page>
  );
}

function Card({ c, choice, set, projects, fold }: { c: PreviewConversation; choice: Choice; set: (change: Partial<Choice>) => void; projects: Project[]; fold: boolean }) {
  const { duplicate } = c;
  const [open, setOpen] = useState(!fold || c.needs_role_review);
  const redactionCount = c.redactions.length - choice.kept.length + choice.custom.length;
  const kinds = [...new Set(choice.findings.map((f) => f.kind))];
  // Judgements about you come first, as full rows; plain concept lists are compact ticks.
  const judged = kinds.filter((k) => !CONCEPT_LISTS.includes(k));
  const listed = kinds.filter((k) => CONCEPT_LISTS.includes(k));
  const update = (id: string, change: Partial<FindingEdit>) => set({ findings: choice.findings.map((f) => (f.id === id ? { ...f, ...change } : f)) });

  return (
    <article className={choice.include ? "import-card" : "import-card off"} aria-label={choice.title}>
      <header>
        <label className="check">
          <input type="checkbox" checked={choice.include} onChange={(e) => set({ include: e.target.checked })} /> Import this conversation
        </label>
        {duplicate.status === "duplicate" && (
          <p className="flag">
            <strong>Duplicate.</strong> Already imported. {duplicate.existing_id && <Link to={`/me/conversations/${duplicate.existing_id}`}>Open it</Link>}
          </p>
        )}
        {duplicate.status === "revision" && (
          <p className="flag">
            <strong>Revision.</strong> A longer or changed copy of one you have. {duplicate.existing_id && <Link to={`/me/conversations/${duplicate.existing_id}`}>Compare with it</Link>}
          </p>
        )}
        {c.needs_role_review && (
          <p className="flag">
            <strong>Check the speakers.</strong> Richard could not tell who said some turns.
          </p>
        )}
      </header>
      <div className="form">
        <Field label="Title" wide>
          <input value={choice.title} maxLength={200} onChange={(e) => set({ title: e.target.value })} />
        </Field>
        <Field label="AI">
          <select value={choice.origin} onChange={(e) => set({ origin: e.target.value as Origin })}>
            {Object.entries(originLabel).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Model">
          <input value={choice.model} maxLength={100} onChange={(e) => set({ model: e.target.value })} />
        </Field>
        <Field label="Project">
          <select value={choice.project_id} onChange={(e) => set({ project_id: e.target.value })}>
            <option value="">None</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </Field>
      </div>

      {fold && (
        <button type="button" className="btn btn-quiet" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Hide" : "Show"} {plural(c.turns.length, "turn")}, {plural(choice.findings.length, "finding")}
          {redactionCount > 0 && `, ${plural(redactionCount, "redaction")}`}
        </button>
      )}
      {open && (
        <>
          <Section title="Turns and redactions">
            <p className="small muted">{redactionCount ? `${plural(redactionCount, "item")} will be removed before saving. Select any other text to remove it too.` : "No secrets detected. Select text in a turn to remove it anyway."}</p>
            <ol className="turns">
              {c.turns.map((t) => (
                <TurnEditor key={t.idx} turn={t} choice={choice} set={set} redactions={c.redactions.filter((r) => r.turn_idx === t.idx)} />
              ))}
            </ol>
          </Section>

          <Section title="Proposed findings" count={choice.findings.filter((f) => f.include).length}>
            <p className="small muted">These are estimates from local rules. Untick what is wrong, or fix it.</p>
            {judged.map((kind) => (
              <fieldset key={kind} className="finding-group">
                <legend>{findingName(kind)}</legend>
                {choice.findings
                  .filter((f) => f.kind === kind)
                  .map((f) => (
                    <FindingRow key={f.id} f={f} update={update} />
                  ))}
              </fieldset>
            ))}
            {listed.map((kind) => {
              const items = choice.findings.filter((f) => f.kind === kind);
              return (
                <fieldset key={kind} className="finding-group">
                  <legend>
                    {findingName(kind)} <span className="count">{items.length}</span>
                  </legend>
                  <div className="picker">
                    {items.map((f) => (
                      <label key={f.id} className="check">
                        <input type="checkbox" checked={f.include} onChange={(e) => update(f.id, { include: e.target.checked })} /> {f.text}
                      </label>
                    ))}
                  </div>
                  <details>
                    <summary>Edit wording, kind or concept</summary>
                    {items.map((f) => (
                      <FindingRow key={f.id} f={f} update={update} />
                    ))}
                  </details>
                </fieldset>
              );
            })}
            <button
              type="button"
              className="btn"
              onClick={() => set({ findings: [...choice.findings, { id: `added-${choice.findings.length + 1}`, include: true, kind: "idea", text: "", concept_slug: "", turn_idxs: [], basis: "Added by you.", confidence: "high" }] })}
            >
              Add a finding
            </button>
          </Section>
        </>
      )}
    </article>
  );
}

function TurnEditor({ turn, choice, set, redactions }: { turn: Turn; choice: Choice; set: (change: Partial<Choice>) => void; redactions: Redaction[] }) {
  const text = useRef<HTMLParagraphElement>(null);
  const role = choice.roles[turn.idx] ?? turn.role;
  const marks = [
    ...redactions.map((r) => ({ start: r.start, end: r.end, id: r.id, label: r.replacement || `[${words(r.kind)}]`, kind: words(r.kind), custom: -1 })),
    ...choice.custom.map((s, i) => ({ ...s, id: `custom-${i}`, label: "[removed by you]", kind: "Your redaction", custom: i })).filter((s) => s.turn_idx === turn.idx),
  ].sort((a, b) => a.start - b.start);

  const redactSelection = () => {
    const selection = window.getSelection();
    const box = text.current;
    if (!box || !selection || selection.isCollapsed || !selection.rangeCount) return toast("Select some text in this turn first.");
    const range = selection.getRangeAt(0);
    const offset = (node: Node, inner: number) => {
      const segment = (node instanceof Element ? node : node.parentElement)?.closest<HTMLElement>("[data-offset]");
      return segment && box.contains(segment) ? Number(segment.dataset.offset) + inner : null;
    };
    const start = offset(range.startContainer, range.startOffset);
    const end = offset(range.endContainer, range.endOffset);
    if (start === null || end === null || end <= start) return toast("Select plain text inside this turn.");
    set({ custom: [...choice.custom, { turn_idx: turn.idx, start, end }] });
    selection.removeAllRanges();
  };

  // Plain segments carry their offset in the original text so selections map back exactly.
  const parts: React.ReactNode[] = [];
  let at = 0;
  const plain = (to: number) => {
    if (to > at) parts.push(<span key={`p${at}`} data-offset={at}>{turn.text.slice(at, to)}</span>);
  };
  for (const m of marks) {
    if (m.start < at) continue;
    plain(m.start);
    const kept = choice.kept.includes(m.id);
    parts.push(
      <span key={m.id} className={kept ? "redaction kept" : "redaction"}>
        {kept ? <span data-offset={m.start}>{turn.text.slice(m.start, m.end)}</span> : <span title={m.kind}>{m.label}</span>}
        <button
          type="button"
          className="linkish"
          aria-label={kept ? `Redact this ${m.kind.toLowerCase()} again` : `Keep the original ${m.kind.toLowerCase()}`}
          onClick={() => {
            if (m.custom >= 0) set({ custom: choice.custom.filter((_, i) => i !== m.custom) });
            else set({ kept: kept ? choice.kept.filter((id) => id !== m.id) : [...choice.kept, m.id] });
          }}
        >
          {kept ? "redact" : "undo"}
        </button>
      </span>,
    );
    at = m.end;
  }
  plain(turn.text.length);

  return (
    <li className={`turn turn-${role}`}>
      <div className="turn-body">
        <div className="turn-role">
          <select aria-label={`Speaker of turn ${turn.idx + 1}`} value={role} onChange={(e) => set({ roles: { ...choice.roles, [turn.idx]: e.target.value as Turn["role"] } })}>
            <option value="user">You</option>
            <option value="assistant">AI</option>
            <option value="unknown">Unknown</option>
          </select>
          <span className="mono muted">{turn.idx + 1}</span>
          <button type="button" className="linkish" onMouseDown={(e) => e.preventDefault()} onClick={redactSelection}>
            Redact selection
          </button>
        </div>
        <p className="pre" ref={text}>
          {parts}
        </p>
      </div>
    </li>
  );
}

/** Optional paid second pass. Hidden unless enabled, and nothing is sent before the payload is shown. */
function External({ previewId, choices, onResult }: { previewId: string; choices: () => unknown[]; onResult: (preview: ImportPreview) => void }) {
  const settings = useApi<Settings>("/settings");
  const canDryRun = useDeclares("/imports/{preview_id}/analyse-external", "post", "dry_run");
  const action = useAction();
  const [check, setCheck] = useState<(ExternalAnalysis & { sent: string }) | null>(null);
  const s = settings.data;
  if (settings.error) return <ErrorNote error={settings.error} onRetry={settings.reload} />;
  if (!s?.external_processing || !s.providers.fireworks.enabled) return null;

  const current = JSON.stringify(choices());
  // A preview of the payload is only valid for the choices it was built from.
  const fresh = check?.sent === current ? check : null;
  const run = async (dry: boolean) => {
    const result = await action.run(() => post<ExternalAnalysis>(`/imports/${previewId}/analyse-external${dry ? "?dry_run=1" : ""}`, { conversations: JSON.parse(current) }));
    if (!result) return;
    if (dry) setCheck({ ...result, sent: current });
    else {
      setCheck(null);
      onResult(result.preview);
      toast("External analysis added its findings.");
    }
  };
  return (
    <Section title="External analysis (optional)">
      {!canDryRun ? (
        <p className="muted">The server cannot show the exact payload before sending yet, so sending is switched off here.</p>
      ) : (
        <>
          <button type="button" className="btn" disabled={action.busy} onClick={() => void run(true)}>
            Show what would be sent
          </button>
          {check && !fresh && <p className="small muted">You changed something since. Show the payload again before sending.</p>}
          {fresh && (
            <>
              <p>
                {fresh.cost_usd === null ? "The cost cannot be worked out because Fireworks rates are not configured." : `Cost: at most ${fmtUsd(fresh.cost_usd)}.`} This exact text leaves your machine if you send it.
              </p>
              <pre className="payload" tabIndex={0}>
                {JSON.stringify(fresh.payload, null, 2)}
              </pre>
              <button type="button" className="btn btn-primary" disabled={action.busy} onClick={() => void run(false)}>
                Send to Fireworks
              </button>
            </>
          )}
          <FormError error={action.error} />
        </>
      )}
    </Section>
  );
}
