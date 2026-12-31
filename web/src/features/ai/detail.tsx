// One development: what is claimed, by whom, how strong the evidence is, and why it matters.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { del, patch, post } from "../../lib/api";
import { fmtDateTime, fmtDay, host, kindLabel, plural, roleLabel, words } from "../../lib/format";
import { invalidate, useApi } from "../../lib/query";
import { Link, navigate } from "../../lib/router";
import type { DevelopmentDetail, Factor, Note } from "../../lib/types";
import { DevEntry, mark, MarkButtons } from "../../ui/dev";
import { ConfirmButton, Empty, Evidence, External, Field, FormError, Levels, Load, Page, Scroller, Section, useAction } from "../../ui/ui";
import { refreshPersonal } from "../me/forms";

const factorName: Record<string, string> = {
  global_importance: "Global importance",
  personal_relevance: "Personal relevance",
  novelty: "Novelty",
  credibility: "Credibility",
  practical_usefulness: "Practical usefulness",
  technical_significance: "Technical significance",
  business_relevance: "Business relevance",
  urgency: "Urgency",
};
const level = (v: number) => (v >= 0.66 ? "high" : v >= 0.33 ? "medium" : "low");
const libraryKind: Record<string, string> = { paper: "paper", repo: "repo", social: "bookmark" };

export function Development({ id }: { id: string }) {
  const q = useApi<DevelopmentDetail>(`/intel/developments/${id}`);
  if (!q.data)
    return (
      <Page title="Development">
        <Load q={q} lines={8}>
          {() => null}
        </Load>
      </Page>
    );
  return <Detail d={q.data} />;
}

function Detail({ d }: { d: DevelopmentDetail }) {
  const action = useAction();
  const [split, setSplit] = useState<string[]>([]);
  const marked = useRef(false);
  // Opening a development means you are aware of it. "Seen" stays yours to undo.
  useEffect(() => {
    if (!marked.current && !d.marks.seen_at) void mark("development", d.id, { seen: true });
    marked.current = true;
  }, [d.id, d.marks.seen_at]);

  const origin = d.sources.find((s) => s.role === "origin") ?? d.sources[0];
  const changed = () => invalidate("/intel", "/home", "/alerts", "/sources", "/connect");
  const merge = (other: string) => void action.run(() => post(`/intel/developments/merge`, { ids: [d.id, other] }), "Merged.").then((r) => r !== undefined && changed());

  return (
    <Page
      title={d.title}
      meta={[kindLabel[d.kind] ?? words(d.kind), d.published_at ? `published ${fmtDay(d.published_at, true)}` : `first seen ${fmtDay(d.first_seen_at, true)}`, plural(d.source_count, "source"), `${d.independent_source_count} independent`].join(" · ")}
      actions={<MarkButtons dev={d} />}
    >
      <p className="entry-foot">
        <Evidence value={d.evidence} label={d.evidence_label} />
        <Levels global={d.global_level} personal={d.personal_level} />
        {d.watch_only && <span className="muted">Weakly sourced: kept in Watch</span>}
        {d.kind === "social" && d.sentiment !== "unknown" && <span className="muted">Sentiment (estimate): {d.sentiment}</span>}
      </p>
      {d.credibility_reason && <p className="entry-why">{d.credibility_reason}</p>}
      {d.summary && <p className="lede">{d.summary}</p>}
      <p>
        Original: <External url={d.primary_url}>{d.primary_source}</External> <span className="muted small">{host(d.primary_url)}</span>
      </p>
      <div className="row">
        <button
          type="button"
          className="btn"
          disabled={action.busy}
          onClick={() =>
            void action
              .run(() => post("/resources", { kind: libraryKind[d.kind] ?? "article", url: d.primary_url, title: d.title, development_id: d.id }), "Added to your library.")
              .then(refreshPersonal)
          }
        >
          Add to library
        </button>
        {origin && <ConfirmButton label={`Mute ${origin.source_name}`} confirm="Stop showing this source?" disabled={action.busy} onConfirm={() => void action.run(() => patch(`/sources/${origin.source_id}`, { muted: true }), `${origin.source_name} muted. Unmute it in Settings.`).then(changed)} />}
      </div>

      <Section title="What is claimed">
        {d.claims.length ? (
          <ul className="ledger">
            {d.claims.map((c) => (
              <li key={c.id} className="entry">
                <p className="observation">{c.assertion}</p>
                <p className="entry-foot">
                  <Evidence value={c.evidence} />
                  {c.scope && <span className="muted">Scope: {c.scope}</span>}
                </p>
                <dl className="facts">
                  <div>
                    <dt>Conditions</dt>
                    <dd>{c.conditions.length ? c.conditions.join("; ") : "none stated"}</dd>
                  </div>
                  <div>
                    <dt>Unknown</dt>
                    <dd>{c.unknowns.length ? c.unknowns.join("; ") : "nothing listed"}</dd>
                  </div>
                  {c.counterevidence && (
                    <div>
                      <dt>Against it</dt>
                      <dd>{c.counterevidence}</dd>
                    </div>
                  )}
                </dl>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No separate claims were extracted. Read the original: the summary above is all Richard has.</Empty>
        )}
      </Section>

      <Section title="Sources" count={d.sources.length}>
        <Scroller label="Sources">
          <table>
            <thead>
              <tr>
                {d.sources.length > 1 && (
                  <th scope="col">
                    <span className="sr-only">Select to split</span>
                  </th>
                )}
                <th scope="col">Source</th>
                <th scope="col">Role</th>
                <th scope="col">Independent</th>
                <th scope="col">Published</th>
              </tr>
            </thead>
            <tbody>
              {d.sources.map((s) => (
                <tr key={s.item_id}>
                  {d.sources.length > 1 && (
                    <td>
                      <input type="checkbox" aria-label={`Select ${s.title} to split off`} checked={split.includes(s.item_id)} onChange={(e) => setSplit(e.target.checked ? [...split, s.item_id] : split.filter((x) => x !== s.item_id))} />
                    </td>
                  )}
                  <th scope="row">
                    <External url={s.url}>{s.title}</External>
                    <small>
                      {s.source_name}
                      {s.author && `, ${s.author}`}
                    </small>
                  </th>
                  <td>
                    {words(s.role)}
                    {s.suggested && <small>Suggested match{s.merge_basis ? `: ${s.merge_basis}` : ""}</small>}
                  </td>
                  <td>{s.independent ? "Yes" : "No"}</td>
                  <td className="mono">{s.published_at ? fmtDay(s.published_at) : <span className="muted">unknown</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Scroller>
        {split.length > 0 && (
          <button
            type="button"
            className="btn"
            disabled={action.busy || split.length === d.sources.length}
            onClick={() =>
              void action.run(() => post(`/intel/developments/${d.id}/split`, { item_ids: split }), "Split into a separate development.").then(() => {
                setSplit([]);
                changed();
              })
            }
          >
            Split {plural(split.length, "source")} into a separate development
          </button>
        )}
      </Section>

      <Section title="Why it ranks where it does">
        <Factors factors={d.factors} weights={d.weights} />
      </Section>

      <Section title="Connected to you">
        {d.personal_links.length ? (
          <ul className="lines">
            {d.personal_links.map((l, i) => (
              <li key={`${l.ref.id}-${i}`}>
                <span className="small muted">{words(l.kind)}</span> <Link to={l.ref.route}>{l.ref.title}</Link>: {l.reason}
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No link to your projects, experiments, concepts or questions.</Empty>
        )}
        {d.concepts.length > 0 && (
          <p className="chips">
            {d.concepts.map((c) => (
              <Link key={c.slug} to={`/me/knowledge/${c.slug}`}>
                {c.name}
              </Link>
            ))}
            {d.companies.map((c) => (
              <Link key={c.id} to={`/ai/companies/${c.id}`}>
                {c.name}
              </Link>
            ))}
            {d.models.map((m) => (
              <Link key={m.id} to={`/ai/models/${m.id}`}>
                {m.name}
              </Link>
            ))}
          </p>
        )}
      </Section>

      <Section title="Your notes">
        <Notes entity={d.id} notes={d.notes} />
      </Section>

      <Section title="History">
        <ul className="lines">
          {!d.versions.length && (
            <li>
              <span className="mono small muted">{fmtDateTime(d.first_seen_at)}</span> First seen
            </li>
          )}
          {d.versions.map((v, i) => (
            <li key={`${v.at}-${i}`}>
              <span className="mono small muted">{fmtDateTime(v.at)}</span> {roleLabel(v.change)}
            </li>
          ))}
        </ul>
        <button type="button" className="btn btn-quiet" disabled={action.busy || d.can_undo === false} onClick={() => void action.run(() => post(`/intel/developments/${d.id}/undo`), "Undone.").then(changed)}>
          Undo last merge or split
        </button>
        <FormError error={action.error} />
      </Section>

      {d.related.length > 0 && (
        <Section title="Related">
          <div className="ledger">
            {d.related.map((r) => (
              <DevEntry
                key={r.id}
                dev={r}
                compact
                actions={false}
                extra={<ConfirmButton label="Same story: merge into this one" confirm="Merge these two?" disabled={action.busy} onConfirm={() => merge(r.id)} />}
              />
            ))}
          </div>
        </Section>
      )}
      <p>
        <button type="button" className="linkish" onClick={() => (history.length > 1 ? history.back() : navigate("/ai"))}>
          Back
        </button>
      </p>
    </Page>
  );
}

function Factors({ factors, weights }: { factors: Factor[]; weights: Record<string, number> }) {
  return (
    <Scroller label="Ranking factors">
      <table className="factors">
        <thead>
          <tr>
            <th scope="col">Factor</th>
            <th scope="col">Level</th>
            <th scope="col">Why</th>
            <th scope="col" className="num">Weight</th>
          </tr>
        </thead>
        <tbody>
          {factors.map((f) => (
            <tr key={f.name}>
              <th scope="row">{factorName[f.name] ?? words(f.name)}</th>
              <td>
                <span data-level={level(f.value)} className="factor-level">
                  {level(f.value)}
                </span>
              </td>
              <td>
                {f.reasons.length ? (
                  f.reasons.map((r) => (
                    <span key={r} className="reason">
                      {r}
                    </span>
                  ))
                ) : (
                  <span className="muted">no reason recorded</span>
                )}
              </td>
              <td className="num">{weights[f.name] ?? <span className="muted">none</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Scroller>
  );
}

function Notes({ entity, notes }: { entity: string; notes: Note[] }) {
  const action = useAction();
  const [editing, setEditing] = useState<string>();
  const done = () => invalidate("/intel/developments", "/notes");
  const add = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const body = String(new FormData(form).get("body")).trim();
    const ok = await action.run(() => post("/notes", { entity_type: "development", entity_id: entity, body }), "Note added.");
    if (ok) {
      form.reset();
      done();
    }
  };
  const save = async (event: FormEvent<HTMLFormElement>, id: string) => {
    event.preventDefault();
    const body = String(new FormData(event.currentTarget).get("body")).trim();
    const ok = await action.run(() => patch(`/notes/${id}`, { body }), "Note saved.");
    if (ok) {
      setEditing(undefined);
      done();
    }
  };
  return (
    <>
      <ul className="ledger">
        {notes.map((n) => (
          <li key={n.id} className="entry">
            {editing === n.id ? (
              <form className="form" onSubmit={(e) => void save(e, n.id)}>
                <Field label="Note" wide>
                  <textarea name="body" rows={3} required defaultValue={n.body} />
                </Field>
                <div className="form-actions">
                  <button className="btn btn-primary" disabled={action.busy}>
                    Save
                  </button>
                </div>
              </form>
            ) : (
              <p className="pre">{n.body}</p>
            )}
            <div className="row">
              <span className="mono small muted">{fmtDateTime(n.updated_at)}</span>
              <button type="button" className="linkish" onClick={() => setEditing(editing === n.id ? undefined : n.id)}>
                {editing === n.id ? "Cancel" : "Edit"}
              </button>
              <ConfirmButton label="Delete" confirm="Delete note?" onConfirm={() => void action.run(() => del(`/notes/${n.id}`), "Note deleted.").then(done)} />
            </div>
          </li>
        ))}
      </ul>
      <form className="form" onSubmit={add}>
        <Field label="Add a note" wide>
          <textarea name="body" rows={2} required maxLength={5000} />
        </Field>
        <FormError error={action.error} />
        <div className="form-actions">
          <button className="btn" disabled={action.busy}>
            Add note
          </button>
        </div>
      </form>
    </>
  );
}
