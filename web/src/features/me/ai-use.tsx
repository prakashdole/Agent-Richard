// AI use: estimates from imported conversations, each correctable through its finding.
import { useState, type FormEvent } from "react";
import { patch } from "../../lib/api";
import { addDays, fmtDay, fmtPct, plural, today, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import type { DependencyReport, Finding, Page as List } from "../../lib/types";
import { Bars } from "../../ui/charts";
import { Empty, FormError, Load, Page, Scroller, Section, Segmented, Select, useAction } from "../../ui/ui";
import { originLabel } from "./conversations";
import { ConceptNames, FindingItem, findingName } from "./findings";
import { refreshPersonal } from "./forms";

const CORRECTABLE = ["delegated_task", "accepted_without_question", "questioned_suggestion", "verified_suggestion", "independent_insight", "decision", "prompt_transfer"] as const;

export function AiUse() {
  const [filters, set] = useFilters();
  const days = filters.get("days") ?? "90";
  const to = today();
  const q = useApi<DependencyReport>("/dependency", { from: addDays(to, 1 - Number(days)), to });
  return (
    <Page title="AI use" meta="How much you hand to AI and what you do yourself. Every figure is an estimate from the conversations you imported.">
      <Segmented label="Period" value={days} onChange={(v) => set({ days: v })} options={[{ value: "30", label: "30 days" }, { value: "90", label: "90 days" }, { value: "365", label: "A year" }]} />
      <Load q={q} empty={(d) => !d.conversations} emptyView={<Empty action={<Link to="/me/import" className="btn">Import conversations</Link>}>No conversations in this period. Without them there is nothing to estimate.</Empty>}>
        {(d) => <Report d={d} />}
      </Load>
    </Page>
  );
}

function Report({ d }: { d: DependencyReport }) {
  const delegated = Object.entries(d.delegated) as [string, number][];
  const total = delegated.reduce((n, [, v]) => n + v, 0);
  const { suggestions: s } = d;
  return (
    <>
      <p className="observation">
        {plural(d.conversations, "conversation")} from {fmtDay(d.from, true)} to {fmtDay(d.to, true)}: {plural(total, "delegated task")} and {plural(d.independent_decisions, "independent decision")}.
      </p>
      {d.caveats.length > 0 && (
        <ul className="caveats">
          {d.caveats.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
      <div className="below">
        <Section title="Delegated to AI">
          {total ? <Bars caption="Delegated tasks by purpose" rows={delegated.map(([k, v]) => ({ key: k, label: words(k), value: v, text: `${v} of ${total}` }))} /> : <Empty>No delegated tasks detected.</Empty>}
        </Section>
        <Section title="AI suggestions">
          {s.of ? (
            <Bars
              caption={`What you did with ${s.of} suggestions`}
              rows={[
                { key: "q", label: "You questioned", value: s.questioned, text: `${s.questioned} of ${s.of}` },
                { key: "v", label: "You verified", value: s.verified, text: `${s.verified} of ${s.of}` },
                { key: "a", label: "Accepted directly", value: s.accepted_directly, text: `${s.accepted_directly} of ${s.of}` },
              ]}
            />
          ) : (
            <Empty>No AI suggestions detected.</Empty>
          )}
        </Section>
      </div>

      <Section title="Your independent share over time">
        <Scroller label="Weekly delegation and independent work">
          <table>
            <thead>
              <tr>
                <th scope="col">Week</th>
                <th scope="col" className="num">Conversations</th>
                <th scope="col" className="num">Delegated</th>
                <th scope="col" className="num">Independent</th>
                <th scope="col" className="num">Activities with AI</th>
                <th scope="col" className="num">Without</th>
                <th scope="col" className="num">Independent share</th>
              </tr>
            </thead>
            <tbody>
              {d.by_week.map((w) => (
                <tr key={w.week}>
                  <th scope="row">{w.week}</th>
                  <td className="num">{w.conversations}</td>
                  <td className="num">{w.delegated}</td>
                  <td className="num">{w.independent}</td>
                  <td className="num">{w.assisted_activities}</td>
                  <td className="num">{w.independent_activities}</td>
                  <td className="num">{w.independent_share === null ? <span className="muted">no data</span> : fmtPct(w.independent_share)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Scroller>
      </Section>

      <Section title="Which AI, for what">
        <Scroller label="Use by model">
          <table>
            <thead>
              <tr>
                <th scope="col">AI and model</th>
                <th scope="col" className="num">Conversations</th>
                <th scope="col">Used for</th>
              </tr>
            </thead>
            <tbody>
              {d.by_model.map((m) => (
                <tr key={`${m.origin}-${m.model}`}>
                  <th scope="row">
                    {originLabel[m.origin]} {m.model && <span className="muted">{m.model}</span>}
                  </th>
                  <td className="num">{m.conversations}</td>
                  <td>
                    {Object.entries(m.purposes)
                      .map(([k, v]) => `${words(k)} ${v}`)
                      .join(", ") || <span className="muted">not classified</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Scroller>
      </Section>

      <div className="below">
        <Section title="Prompts carried between models">
          {d.prompt_transfers.length ? (
            <ul className="lines">
              {d.prompt_transfers.map((t) => (
                <li key={`${t.from}-${t.to}`}>
                  {t.from} to {t.to}: {plural(t.count, "time")}.{" "}
                  {t.examples.map((e) => (
                    <Link key={e.id} to={e.route}>
                      {e.title}{" "}
                    </Link>
                  ))}
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No prompt was found in more than one AI.</Empty>
          )}
        </Section>
        <Section title="Projects where AI did much of the work">
          {d.ai_heavy_projects.length ? (
            <ul className="ledger">
              {d.ai_heavy_projects.map((p) => (
                <ShareRow key={p.project.id} p={p} />
              ))}
            </ul>
          ) : (
            <Empty>No project stands out.</Empty>
          )}
        </Section>
      </div>
      <Corrections />
    </>
  );
}

function ShareRow({ p }: { p: DependencyReport["ai_heavy_projects"][number] }) {
  const action = useAction();
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const raw = String(new FormData(event.currentTarget).get("share")).trim();
    const ok = await action.run(() => patch(`/projects/${p.project.id}`, { ai_share_owner: raw === "" ? null : Number(raw) / 100 }), "Your figure saved.");
    if (ok) refreshPersonal();
  };
  return (
    <li className="entry">
      <h3>
        <Link to={`/me/projects/${p.project.id}`}>{p.project.name}</Link>
      </h3>
      <p>
        {p.owner_value !== null ? `${fmtPct(p.owner_value)} (your figure)` : p.ai_share !== null ? `${fmtPct(p.ai_share)} (estimate)` : "Share unknown"}
        <span className="small muted"> {p.basis}</span>
      </p>
      <form className="row" onSubmit={submit}>
        <label className="field field-inline">
          <span className="field-label">AI share, your view (%)</span>
          <input type="number" name="share" min={0} max={100} defaultValue={p.owner_value === null ? "" : p.owner_value * 100} />
        </label>
        <button className="btn" disabled={action.busy}>
          Save
        </button>
      </form>
      <FormError error={action.error} />
    </li>
  );
}

function Corrections() {
  const [kind, setKind] = useState<string>("delegated_task");
  const q = useApi<List<Finding>>("/findings", { kind, limit: 50 });
  return (
    <Section title="Correct the estimates">
      <p className="muted small">The figures above are counted from these findings. Reject or edit any that are wrong.</p>
      <ConceptNames />
      <Select label="Finding kind" value={kind} onChange={setKind} options={CORRECTABLE.map((k): [string, string] => [k, findingName(k)])} />
      <Load q={q} empty={(d) => !d.items.length} emptyView={<Empty>No findings of this kind.</Empty>}>
        {(d) => (
          <ul className="ledger">
            {d.items.map((f) => (
              <FindingItem key={f.id} f={f} showSource />
            ))}
          </ul>
        )}
      </Load>
    </Section>
  );
}
