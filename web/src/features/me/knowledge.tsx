// Knowledge: 14 domains, concept statuses with their evidence kept apart. No quizzes, no scores.
import { useMemo, type FormEvent } from "react";
import { patch, post } from "../../lib/api";
import { domainLabel, fmtDay, plural, statusLabel, words } from "../../lib/format";
import { invalidate, useApi } from "../../lib/query";
import { Link, navigate, useFilters } from "../../lib/router";
import type { ConceptDetail, ConceptRef, ConceptStatus, ConceptSummary, Domain, EvidenceStrength, Page as List, Settings } from "../../lib/types";
import { DevEntry } from "../../ui/dev";
import { Empty, Field, FormError, Load, Page, Scroller, SearchBox, Section, Segmented, Select, useAction } from "../../ui/ui";
import { FindingItem } from "./findings";
import { refreshPersonal } from "./forms";

const STATUSES = Object.keys(statusLabel) as ConceptStatus[];
type Summary = ConceptSummary;
export function Status({ value, source }: { value: ConceptStatus; source?: "derived" | "owner" }) {
  return (
    <span className={`cstatus cs-${value}`}>
      {statusLabel[value] ?? words(value)}
      {source === "owner" && <span className="muted"> (set by you)</span>}
    </span>
  );
}

export function Knowledge() {
  const [filters, set] = useFilters();
  const domain = filters.get("domain") ?? "";
  const status = filters.get("status") ?? "";
  const q = filters.get("q") ?? "";
  const curriculum = filters.get("curriculum") === "1";
  const view = (filters.get("view") as "list" | "order") || "list";
  const domains = useApi<Domain[]>("/knowledge/domains");
  const scoped = !!(domain || status || q || curriculum);
  const concepts = useApi<List<Summary>>(scoped ? "/knowledge/concepts" : null, { domain, status, q, curriculum, limit: 500, cursor: filters.get("cursor") });

  return (
    <Page title="Knowledge" meta="Statuses come from recorded evidence. You can override any of them.">
      <div className="filters">
        <Select label="Domain" value={domain} onChange={(v) => set({ domain: v, cursor: null })} all="All domains" options={Object.entries(domainLabel)} />
        <Select label="Status" value={status} onChange={(v) => set({ status: v, cursor: null })} all="Any status" options={STATUSES.map((s): [string, string] => [s, statusLabel[s]])} />
        <SearchBox label="Concept" value={q} onCommit={(v) => set({ q: v, cursor: null })} />
        <label className="check">
          <input type="checkbox" checked={curriculum} onChange={(e) => set({ curriculum: e.target.checked ? "1" : null, cursor: null })} /> In my curriculum
        </label>
      </div>

      {!scoped && (
        <Load q={domains} empty={(d) => !d.length} emptyView={<Empty>The concept list is not loaded yet. It is created on the server's first start.</Empty>}>
          {(d) => (
            <Scroller label="Knowledge by domain">
              <table className="domains">
                <thead>
                  <tr>
                    <th scope="col">Domain</th>
                    <th scope="col">Where its concepts stand</th>
                    <th scope="col" className="num">Demonstrated</th>
                    <th scope="col">Last activity</th>
                  </tr>
                </thead>
                <tbody>
                  {d.map((row) => {
                    const present = STATUSES.filter((s) => row.by_status[s]);
                    return (
                      <tr key={row.id}>
                        <th scope="row">
                          <Link to={`/me/knowledge?domain=${row.id}`}>{row.name}</Link>
                          <small>{plural(row.concept_count, "concept")}</small>
                        </th>
                        <td>
                          <span className="strip" aria-hidden="true">
                            {present.map((s) => (
                              <i key={s} className={`cs-${s}`} style={{ flexGrow: row.by_status[s] }} />
                            ))}
                          </span>
                          <small>{present.map((s) => `${row.by_status[s]} ${statusLabel[s].toLowerCase()}`).join(", ")}</small>
                        </td>
                        <td className="num">
                          {row.demonstrated.count} of {row.demonstrated.of}
                        </td>
                        <td className="mono">{row.last_activity_at ? fmtDay(row.last_activity_at) : <span className="muted">never</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Scroller>
          )}
        </Load>
      )}

      {scoped && (
        <>
          <Segmented label="View" value={view} onChange={(v) => set({ view: v })} options={[{ value: "list", label: "List" }, { value: "order", label: "Prerequisite order" }]} />
          <Load q={concepts} empty={(d) => !d.items.length} emptyView={<Empty>No concept matches these filters.</Empty>}>
            {(d) => (
              <>
                <p className="small muted">{plural(d.total ?? d.items.length, "concept")}</p>
                {view === "order" ? <Order items={d.items} /> : <ConceptTable items={d.items} />}
                {d.next_cursor && (
                  <button type="button" className="btn" onClick={() => set({ cursor: d.next_cursor })}>
                    Next page
                  </button>
                )}
              </>
            )}
          </Load>
        </>
      )}
      <details>
        <summary>Add a concept that is missing</summary>
        <NewConcept />
      </details>
    </Page>
  );
}

function ConceptTable({ items }: { items: Summary[] }) {
  return (
    <Scroller label="Concepts">
      <table>
        <thead>
          <tr>
            <th scope="col">Concept</th>
            <th scope="col">Status</th>
            <th scope="col" className="num">Self-reported</th>
            <th scope="col" className="num">Inferred</th>
            <th scope="col" className="num">Demonstrated</th>
            <th scope="col" className="num">Questions</th>
            <th scope="col">Last seen</th>
          </tr>
        </thead>
        <tbody>
          {items.map((c) => (
            <tr key={c.slug}>
              <th scope="row">
                <Link to={`/me/knowledge/${c.slug}`}>{c.name}</Link>
                <small>
                  {domainLabel[c.domain] ?? c.domain}
                  {c.in_curriculum ? ", in curriculum" : ""}
                </small>
              </th>
              <td>
                <Status value={c.status} source={c.status_source} />
              </td>
              <td className="num">{c.evidence_counts.self_reported}</td>
              <td className="num">{c.evidence_counts.inferred}</td>
              <td className="num">{c.evidence_counts.demonstrated}</td>
              <td className="num">{c.questions}</td>
              <td className="mono">{c.last_seen_at ? fmtDay(c.last_seen_at) : <span className="muted">never</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Scroller>
  );
}

/** Columns by prerequisite depth: everything in a column only needs concepts to its left. */
function Order({ items }: { items: Summary[] }) {
  const { columns, needs } = useMemo(() => {
    const bySlug = new Map(items.map((c) => [c.slug, c]));
    const needs = new Map(items.map((c) => [c.slug, c.prerequisite_slugs.filter((s) => bySlug.has(s))]));
    const depth = new Map<string, number>();
    const measure = (slug: string, seen: Set<string>): number => {
      if (depth.has(slug)) return depth.get(slug)!;
      if (seen.has(slug)) return 0;
      seen.add(slug);
      const d = Math.max(-1, ...(needs.get(slug) ?? []).map((p) => measure(p, seen))) + 1;
      depth.set(slug, d);
      return d;
    };
    items.forEach((c) => measure(c.slug, new Set()));
    const columns: Summary[][] = [];
    for (const c of items) (columns[depth.get(c.slug) ?? 0] ??= []).push(c);
    return { columns: columns.filter(Boolean), needs: new Map([...needs].map(([k, v]) => [k, v.map((s) => bySlug.get(s)!.name)])) };
  }, [items]);
  return (
    <ol className="order" aria-label="Concepts in prerequisite order">
        {columns.map((column, i) => (
          <li key={i}>
            <p className="entry-meta">{i === 0 ? "Starting points" : `Builds on step ${i}`}</p>
            <ul className="lines">
              {column.map((c) => (
                <li key={c.slug}>
                  <Link to={`/me/knowledge/${c.slug}`}>{c.name}</Link>
                  <Status value={c.status} />
                  {needs.get(c.slug)?.length ? <small className="muted">needs {needs.get(c.slug)!.join(", ")}</small> : null}
                </li>
              ))}
            </ul>
          </li>
        ))}
    </ol>
  );
}

function NewConcept() {
  const action = useAction();
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const created = await action.run(() => post<ConceptDetail>("/knowledge/concepts", { name: data.get("name"), domain: data.get("domain"), description: String(data.get("description")).trim() || null }), "Concept added.");
    if (created) {
      refreshPersonal();
      navigate(`/me/knowledge/${created.slug}`);
    }
  };
  return (
    <form className="form" onSubmit={submit}>
      <Field label="Name">
        <input name="name" required minLength={2} maxLength={80} />
      </Field>
      <Field label="Domain">
        <select name="domain">
          {Object.entries(domainLabel).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </Field>
      <Field label="One-line description" wide>
        <input name="description" maxLength={300} />
      </Field>
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={action.busy}>
          Add concept
        </button>
      </div>
    </form>
  );
}

const STRENGTHS: [EvidenceStrength, string, string][] = [
  ["self_reported", "Self-reported", "What you said you understand."],
  ["inferred", "Inferred", "Guessed from conversations and reading. It never raises a status past explored."],
  ["demonstrated", "Demonstrated", "Recorded work: projects, experiments and things you built."],
];

function Refs({ title, items }: { title: string; items: ConceptRef[] }) {
  return (
    <div>
      <h3 className="sub">{title}</h3>
      {items.length ? (
        <ul className="lines">
          {items.map((c) => (
            <li key={c.slug}>
              <Link to={`/me/knowledge/${c.slug}`}>{c.name}</Link> <Status value={c.status} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted small">None recorded.</p>
      )}
    </div>
  );
}

export function Concept({ slug }: { slug: string }) {
  const q = useApi<ConceptDetail>(`/knowledge/concepts/${slug}`);
  if (!q.data)
    return (
      <Page title="Concept">
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  return <Detail c={q.data} />;
}

function Follow({ slug }: { slug: string }) {
  const settings = useApi<Settings>("/settings");
  const action = useAction();
  const followed = settings.data?.followed_topics;
  if (!followed) return null;
  const on = followed.includes(slug);
  return (
    <button
      type="button"
      className="btn"
      aria-pressed={on}
      disabled={action.busy}
      onClick={() =>
        void action
          .run(() => patch("/settings", { followed_topics: on ? followed.filter((s) => s !== slug) : [...followed, slug] }), on ? "No longer following this topic." : "Following this topic.")
          .then(() => invalidate("/settings", "/home", "/intel"))
      }
    >
      {on ? "Following" : "Follow topic"}
    </button>
  );
}

function Detail({ c }: { c: ConceptDetail }) {
  const action = useAction();
  const update = async (body: Record<string, unknown>, done: string) => {
    const result = await action.run(() => patch(`/knowledge/concepts/${c.slug}`, body), done);
    if (result) refreshPersonal();
  };
  const report = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement;
    const note = String(new FormData(event.currentTarget).get("note")).trim() || null;
    void update({ self_report: { understood: submitter.value === "yes", note } }, "Recorded as your own report.");
  };
  const addEvidence = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const ok = await action.run(() => post("/knowledge/evidence", { slug: c.slug, strength: "demonstrated", kind: data.get("kind"), note: String(data.get("note")).trim() }), "Evidence recorded.");
    if (ok) {
      form.reset();
      refreshPersonal();
    }
  };

  return (
    <Page title={c.name} meta={`${domainLabel[c.domain] ?? c.domain}${c.aliases.length ? `. Also called ${c.aliases.join(", ")}` : ""}`} actions={<Follow slug={c.slug} />}>
      <p className="observation">
        <Status value={c.status} source={c.status_source} />
      </p>
      {c.description && <p>{c.description}</p>}
      <ul className="trace" aria-label="How this status was worked out">
        {c.status_explanation.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>

      <Section title="Evidence">
        <div className="three">
          {STRENGTHS.map(([strength, label, hint]) => {
            const items = c.evidence.filter((e) => e.strength === strength);
            return (
              <div key={strength} data-strength={strength}>
                <h3 className="sub">
                  {label} <span className="count">{items.length}</span>
                </h3>
                <p className="small muted">{hint}</p>
                <ul className="lines">
                  {items.map((e) => (
                    <li key={e.id}>
                      <span className="mono small muted">{fmtDay(e.at)}</span> {words(e.kind)}
                      {e.note && <>: {e.note}</>}
                      {e.source && (
                        <>
                          {" "}
                          <Link to={e.source.route}>{e.source.title}</Link>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      </Section>

      <Section title="Where it sits">
        <div className="chain">
          <Refs title="Builds on" items={c.prerequisites} />
          <Refs title="Leads to" items={c.dependents} />
          {c.children.length > 0 && <Refs title="Includes" items={c.children} />}
        </div>
      </Section>

      <Section title="Your say">
        <form className="form" onSubmit={report}>
          <Field label="Note (optional)" wide>
            <input name="note" maxLength={1000} placeholder="Where this understanding comes from" />
          </Field>
          <div className="form-actions">
            <button className="btn" value="yes" disabled={action.busy}>
              I understand this
            </button>
            <button className="btn btn-quiet" value="no" disabled={action.busy}>
              I do not yet
            </button>
          </div>
        </form>
        <div className="filters">
          <Select
            label="Override status"
            value={c.status_source === "owner" ? c.status : ""}
            onChange={(v) => void update({ owner_status: v || null }, v ? "Status set by you." : "Back to the derived status.")}
            all="Automatic"
            options={STATUSES.map((s): [string, string] => [s, statusLabel[s]])}
          />
          <label className="check">
            <input type="checkbox" checked={c.in_curriculum} onChange={(e) => void update({ in_curriculum: e.target.checked }, "Curriculum updated.")} /> In my curriculum
          </label>
        </div>
        <details>
          <summary>Record work that demonstrates it</summary>
          <form className="form" onSubmit={addEvidence}>
            <Field label="Kind of work">
              <select name="kind">
                <option value="project">Project</option>
                <option value="experiment">Experiment</option>
                <option value="code">Code I wrote</option>
                <option value="writing">Explanation I wrote</option>
                <option value="other">Other</option>
              </select>
            </Field>
            <Field label="What shows it?" wide>
              <input name="note" required maxLength={1000} />
            </Field>
            <div className="form-actions">
              <button className="btn" disabled={action.busy}>
                Record evidence
              </button>
            </div>
          </form>
        </details>
        <FormError error={action.error} />
      </Section>

      <Section title="Open questions" count={c.open_questions.length}>
        {c.open_questions.length ? (
          <ul className="ledger">
            {c.open_questions.map((f) => (
              <FindingItem key={f.id} f={f} showSource />
            ))}
          </ul>
        ) : (
          <Empty>No unanswered questions recorded for this concept.</Empty>
        )}
      </Section>
      <Section title="Related developments">
        {c.related_developments.length ? (
          <div className="ledger">
            {c.related_developments.map((d) => (
              <DevEntry key={d.id} dev={d} compact />
            ))}
          </div>
        ) : (
          <Empty>No AI developments mention this concept yet.</Empty>
        )}
      </Section>
    </Page>
  );
}
