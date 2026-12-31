// Extraordinary capabilities: who showed what, under which conditions, and whether it was reproduced.
import { useState, type FormEvent } from "react";
import { post } from "../../lib/api";
import { fmtDay, roleLabel, words } from "../../lib/format";
import { invalidate, useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import { asList, type Capability, type Listish } from "../../lib/types";
import { Empty, Evidence, evidenceLabel, External, Field, FormError, Load, Page, Select, useAction } from "../../ui/ui";

export function Capabilities() {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const q = useApi<Listish<Capability>>("/intel/capabilities", { limit: 200 });
  const [adding, setAdding] = useState(false);
  const all = asList(q.data);
  const shown = all.filter((c) => (!f("category") || c.category === f("category")) && (!f("credibility") || c.credibility === f("credibility")) && (!f("reproduced") || c.reproduced === f("reproduced")));
  const categories = [...new Set(all.map((c) => c.category).filter(Boolean))];
  return (
    <Page
      title="Extraordinary capabilities"
      meta="Demonstrations and failure cases, each with its conditions."
      actions={
        <button type="button" className="btn" aria-expanded={adding} onClick={() => setAdding(!adding)}>
          {adding ? "Close form" : "Record a demonstration"}
        </button>
      }
    >
      {adding && <NewCapability onDone={() => setAdding(false)} />}
      <div className="filters">
        <Select label="Category" value={f("category")} onChange={(category) => set({ category })} all="Any category" options={categories.map((c): [string, string] => [c, words(c)])} />
        <Select label="Credibility" value={f("credibility")} onChange={(credibility) => set({ credibility })} all="Any" options={["high", "medium", "low", "unknown"].map((v): [string, string] => [v, words(v)])} />
        <Select label="Reproduced" value={f("reproduced")} onChange={(reproduced) => set({ reproduced })} all="Any" options={["yes", "partial", "no", "unknown"].map((v): [string, string] => [v, words(v)])} />
      </div>
      <Load q={q} empty={() => !shown.length} emptyView={<Empty>{all.length ? "No demonstration matches these filters." : "No demonstrations recorded yet. They arrive from sources, or you can record one with its link."}</Empty>}>
        {() => (
          <ul className="ledger">
            {shown.map((c) => (
              <li key={c.id} className="entry" id={c.id}>
                <p className="entry-meta">
                  <span>{c.category ? words(c.category) : "Uncategorised"}</span>
                  <span>{c.discovered_at ? fmtDay(c.discovered_at, true) : "date unknown"}</span>
                </p>
                <h3>{c.development_id ? <Link to={`/ai/d/${c.development_id}`}>{c.title}</Link> : c.title}</h3>
                <p className="entry-foot">
                  <Evidence value={c.evidence} />
                  <span>Credibility: {c.credibility}</span>
                  <span>Reproduced by others: {c.reproduced}</span>
                </p>
                <p className="entry-why">{c.credibility_reason}</p>
                <Stated c={c} />
              </li>
            ))}
          </ul>
        )}
      </Load>
    </Page>
  );
}

/** Only what a source stated is shown; the rest is named once instead of as a grid of dashes. */
function Stated({ c }: { c: Capability }) {
  const fields: [label: string, name: string, value: string | null][] = [
    ["What happened", "what happened", c.what_happened],
    ["Model", "model", c.model],
    ["Shown by", "who showed it", c.discovered_by],
    ["Conditions", "conditions", c.conditions],
    ["Limitations", "limitations", c.limitations],
  ];
  const missing = fields.filter(([, , value]) => !value).map(([, name]) => name);
  if (!c.demo_url) missing.push("a link to the demonstration");
  return (
    <>
      <dl className="facts">
        {fields
          .filter(([, , value]) => value)
          .map(([label, , value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        {/* Always shown: "unknown" is itself the finding here. */}
        <div>
          <dt>Could earlier models do it?</dt>
          <dd>{words(c.previous_models)}</dd>
        </div>
      </dl>
      {missing.length > 0 && <p className="small muted">Not stated: {missing.join(", ")}.</p>}
      {(c.demo_url || c.reproductions.length > 0) && (
        <p className="row small">
          {c.demo_url && <External url={c.demo_url}>Original demonstration</External>}
          {c.reproductions.map((r) => (
            <External key={r.url} url={r.url}>
              {roleLabel(r.note)}
            </External>
          ))}
        </p>
      )}
    </>
  );
}

function NewCapability({ onDone }: { onDone: () => void }) {
  const action = useAction();
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const body: Record<string, unknown> = {};
    for (const [key, value] of data) if (String(value).trim()) body[key] = String(value).trim();
    const ok = await action.run(() => post("/intel/capabilities", body), "Demonstration recorded.");
    if (ok) {
      invalidate("/intel", "/home");
      onDone();
    }
  };
  return (
    <form className="form" onSubmit={submit}>
      <Field label="Title" wide>
        <input name="title" required minLength={3} maxLength={300} autoFocus />
      </Field>
      <Field label="Category">
        <input name="category" maxLength={80} placeholder="visual reasoning" />
      </Field>
      <Field label="Model">
        <input name="model" maxLength={200} />
      </Field>
      <Field label="Shown by">
        <input name="discovered_by" maxLength={200} />
      </Field>
      <Field label="Date">
        <input type="date" name="discovered_at" />
      </Field>
      <Field label="Link to the demonstration" wide>
        <input type="url" name="demo_url" />
      </Field>
      <Field label="What exactly happened" wide>
        <textarea name="what_happened" rows={3} />
      </Field>
      <Field label="Experimental conditions" wide>
        <textarea name="conditions" rows={2} />
      </Field>
      <Field label="Evidence">
        <select name="evidence" defaultValue="unverified">
          {Object.entries(evidenceLabel).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Reproduced">
        <select name="reproduced" defaultValue="unknown">
          {["unknown", "yes", "partial", "no"].map((v) => (
            <option key={v} value={v}>
              {words(v)}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Limitations" wide>
        <input name="limitations" />
      </Field>
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={action.busy}>
          Record
        </button>
      </div>
    </form>
  );
}
