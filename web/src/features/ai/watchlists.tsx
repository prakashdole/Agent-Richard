// Watchlists of companies, topics and models, and each company's timeline.
import { useState, type FormEvent } from "react";
import { del, patch, post } from "../../lib/api";
import { fmtDay, words } from "../../lib/format";
import { useDeclares } from "../../lib/openapi";
import { invalidate, useApi } from "../../lib/query";
import { Link } from "../../lib/router";
import { asList, type Company, type ConceptRef, type Listish, type ModelSummary, type Paper, type Repo, type TimelineEntry, type Watchlist } from "../../lib/types";
import { ConfirmButton, Empty, External, Field, FormError, Load, Page, Section, useAction } from "../../ui/ui";
import { ModelTable } from "./models";
import { PaperRow } from "./papers";

const changed = () => invalidate("/intel", "/home", "/alerts");
const NOTIFY: [keyof Watchlist["notify"], string][] = [
  ["breaking", "Breaking news"],
  ["models", "Model releases"],
  ["papers", "Papers"],
  ["pricing", "Price changes"],
  ["github", "GitHub activity"],
  ["people", "Hires and departures"],
];

export function Watchlists() {
  const lists = useApi<Listish<Watchlist>>("/intel/watchlists");
  const companies = useApi<Listish<Company>>("/intel/companies", { limit: 200 });
  const canAddCompany = useDeclares("/intel/companies", "post");
  const [editing, setEditing] = useState<string | null>(null);
  const all = asList(companies.data);
  const name = (id: string) => all.find((c) => c.id === id)?.name ?? id;
  const action = useAction();
  return (
    <Page
      title="Watchlists"
      actions={
        <button type="button" className="btn btn-primary" aria-expanded={editing === "new"} onClick={() => setEditing(editing === "new" ? null : "new")}>
          New watchlist
        </button>
      }
    >
      {editing === "new" && <WatchlistForm companies={all} onDone={() => setEditing(null)} />}
      <Load q={lists} empty={(d) => !asList(d).length} emptyView={<Empty>No watchlists yet. Create one to follow companies, topics or models; matching news appears on Today.</Empty>}>
        {(d) => (
          <ul className="ledger">
            {asList(d).map((w) => (
              <li key={w.id} className="entry">
                <h3>{w.name}</h3>
                <p>
                  {w.companies.map((c) => (
                    <Link key={c} to={`/ai/companies/${c}`} className="chip">
                      {name(c)}
                    </Link>
                  ))}
                </p>
                <p className="small muted">{[w.topics.length && `Topics: ${w.topics.join(", ")}`, w.models.length && `Models: ${w.models.join(", ")}`, `Notifies: ${NOTIFY.filter(([k]) => w.notify[k]).map(([, l]) => (l === "GitHub activity" ? l : l.toLowerCase())).join(", ") || "nothing"}`].filter(Boolean).join(". ")}</p>
                <div className="row">
                  <button type="button" className="btn btn-quiet" aria-expanded={editing === w.id} onClick={() => setEditing(editing === w.id ? null : w.id)}>
                    {editing === w.id ? "Cancel" : "Edit"}
                  </button>
                  <ConfirmButton label="Delete" confirm="Delete watchlist?" disabled={action.busy} onConfirm={() => void action.run(() => del(`/intel/watchlists/${w.id}`), "Watchlist deleted.").then(changed)} />
                </div>
                {editing === w.id && <WatchlistForm initial={w} companies={all} onDone={() => setEditing(null)} />}
              </li>
            ))}
          </ul>
        )}
      </Load>
      <Section title="Companies and researchers">
        <Load q={companies} empty={(d) => !asList(d).length} emptyView={<Empty>No companies are set up yet.</Empty>}>
          {() => (
            <ul className="company-grid">
              {all.map((c) => (
                <li key={c.id}>
                  <Link to={`/ai/companies/${c.id}`}>{c.name}</Link>
                  <label className="check small">
                    <input
                      type="checkbox"
                      checked={c.watched}
                      onChange={(e) => void action.run(() => patch(`/intel/companies/${c.id}`, { watched: e.target.checked }), e.target.checked ? `Watching ${c.name}.` : `Stopped watching ${c.name}.`).then(changed)}
                      aria-label={`Watch ${c.name}`}
                    />
                    Watch
                  </label>
                </li>
              ))}
            </ul>
          )}
        </Load>
        {canAddCompany && <NewCompany />}
      </Section>
    </Page>
  );
}

const split = (v: FormDataEntryValue | null) =>
  String(v ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

function WatchlistForm({ initial, companies, onDone }: { initial?: Watchlist; companies: Company[]; onDone: () => void }) {
  const action = useAction();
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const body = {
      name: String(data.get("name")).trim(),
      companies: data.getAll("company").map(String),
      topics: split(data.get("topics")),
      models: split(data.get("models")),
      notify: Object.fromEntries(NOTIFY.map(([k]) => [k, data.get(k) === "on"])),
    };
    const ok = await action.run(() => (initial ? patch(`/intel/watchlists/${initial.id}`, body) : post("/intel/watchlists", body)), initial ? "Watchlist saved." : "Watchlist created.");
    if (ok) {
      changed();
      onDone();
    }
  };
  return (
    <form className="form" onSubmit={submit}>
      <Field label="Name" wide>
        <input name="name" required maxLength={80} defaultValue={initial?.name} autoFocus />
      </Field>
      <fieldset className="picker field-wide">
        <legend>Companies</legend>
        {companies.map((c) => (
          <label key={c.id} className="check">
            <input type="checkbox" name="company" value={c.id} defaultChecked={initial?.companies.includes(c.id)} /> {c.name}
          </label>
        ))}
      </fieldset>
      <Field label="Topics (comma separated)" wide>
        <input name="topics" defaultValue={initial?.topics.join(", ")} placeholder="speculative-decoding, jepa" />
      </Field>
      <Field label="Models (comma separated)" wide>
        <input name="models" defaultValue={initial?.models.join(", ")} />
      </Field>
      <fieldset className="picker field-wide">
        <legend>Notify me about</legend>
        {NOTIFY.map(([k, label]) => (
          <label key={k} className="check">
            <input type="checkbox" name={k} defaultChecked={initial ? initial.notify[k] : k === "breaking" || k === "models"} /> {label}
          </label>
        ))}
      </fieldset>
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={action.busy}>
          {initial ? "Save watchlist" : "Create watchlist"}
        </button>
      </div>
    </form>
  );
}

function NewCompany() {
  const action = useAction();
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const text = (k: string) => String(data.get(k) ?? "").trim() || null;
    const ok = await action.run(() => post("/intel/companies", { name: text("name"), kind: data.get("kind"), url: text("url"), github_org: text("github_org") }), "Added to watched companies.");
    if (ok) {
      form.reset();
      changed();
    }
  };
  return (
    <details>
      <summary>Add a company or researcher</summary>
      <form className="form" onSubmit={submit}>
        <Field label="Name">
          <input name="name" required minLength={2} maxLength={80} />
        </Field>
        <Field label="Kind">
          <select name="kind">
            <option value="company">Company</option>
            <option value="lab">Lab</option>
            <option value="researcher">Researcher</option>
          </select>
        </Field>
        <Field label="Website">
          <input name="url" type="url" />
        </Field>
        <Field label="GitHub organisation">
          <input name="github_org" />
        </Field>
        <FormError error={action.error} />
        <div className="form-actions">
          <button className="btn" disabled={action.busy}>
            Add
          </button>
        </div>
      </form>
    </details>
  );
}

type CompanyDetail = { company: Company; timeline: TimelineEntry[]; models: ModelSummary[]; papers: Paper[]; repos: Repo[]; research_directions: { concept: ConceptRef; count: number }[] };

export function CompanyView({ id }: { id: string }) {
  const q = useApi<CompanyDetail>(`/intel/companies/${id}`);
  const action = useAction();
  const d = q.data;
  if (!d)
    return (
      <Page title="Company">
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  return (
    <Page
      title={d.company.name}
      meta={words(d.company.kind)}
      actions={
        <>
          <button type="button" className="btn" aria-pressed={d.company.watched} disabled={action.busy} onClick={() => void action.run(() => patch(`/intel/companies/${id}`, { watched: !d.company.watched })).then(changed)}>
            {d.company.watched ? "Watching" : "Watch"}
          </button>
          {d.company.url && (
            <External url={d.company.url} className="btn">
              Website
            </External>
          )}
        </>
      }
    >
      <Section title="Timeline">
        {d.timeline.length ? (
          <ol className="timeline">
            {d.timeline.map((e, i) => (
              <li key={`${e.at}-${i}`}>
                <time className="mono" dateTime={e.at}>
                  {fmtDay(e.at)}
                </time>
                <span className="small muted">{words(e.kind)}</span>
                <span>{e.development_id ? <Link to={`/ai/d/${e.development_id}`}>{e.title}</Link> : <External url={e.url}>{e.title}</External>}</span>
              </li>
            ))}
          </ol>
        ) : (
          <Empty>Nothing recorded for {d.company.name} yet.</Empty>
        )}
      </Section>
      <Section title="Research directions">
        {d.research_directions.length ? (
          <ul className="lines">
            {d.research_directions.map((r) => (
              <li key={r.concept.slug}>
                <Link to={`/me/knowledge/${r.concept.slug}`}>{r.concept.name}</Link> <span className="mono small muted">{r.count}</span>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>Not enough recorded work to show a direction.</Empty>
        )}
      </Section>
      <Section title="Models">{d.models.length ? <ModelTable models={d.models} label={`${d.company.name} models`} markNew /> : <Empty>No models recorded.</Empty>}</Section>
      <Section title="Papers">
        {d.papers.length ? (
          <ul className="ledger">
            {d.papers.map((p) => (
              <PaperRow key={p.id} p={p} />
            ))}
          </ul>
        ) : (
          <Empty>No papers recorded.</Empty>
        )}
      </Section>
      <Section title="GitHub">
        {d.repos.length ? (
          <ul className="lines">
            {d.repos.map((r) => (
              <li key={r.id}>
                <Link to={`/ai/github/${r.id}`}>{r.id}</Link> <span className="small muted">{r.description}</span>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No repositories recorded.</Empty>
        )}
      </Section>
    </Page>
  );
}
