// Analytics: week, month and quarter against the one before. Counts with denominators, no scores.
import { domainLabel, fmtDay, fmtPct, plural, statusLabel } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import type { Analytics as Report, ConceptStatus } from "../../lib/types";
import { Bars } from "../../ui/charts";
import { Empty, Load, Page, Scroller, Section, Segmented } from "../../ui/ui";

const domain = (d: string) => domainLabel[d] ?? d;
const change = (now: number, before: number) => (now === before ? "no change" : `${now > before ? "up" : "down"} from ${before}`);
const sum = (r: Partial<Record<ConceptStatus, number>>, keys: ConceptStatus[]) => keys.reduce((n, k) => n + (r[k] ?? 0), 0);
const EXPLORED: ConceptStatus[] = ["explored", "understood", "applied", "implemented", "verified", "needs_attention"];

function Ranked({ title, rows, empty }: { title: string; rows: { key: string; label: React.ReactNode; count: number; previous: number }[]; empty: string }) {
  return (
    <Section title={title}>
      {rows.length ? (
        <Scroller label={title}>
          <table>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col" className="num">Now</th>
                <th scope="col">Against last period</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key}>
                  <th scope="row">{r.label}</th>
                  <td className="num">{r.count}</td>
                  <td>{change(r.count, r.previous)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Scroller>
      ) : (
        <Empty>{empty}</Empty>
      )}
    </Section>
  );
}

export function Analytics() {
  const [filters, set] = useFilters();
  const period = (filters.get("period") as Report["period"]) || "week";
  const q = useApi<Report>("/analytics", { period });
  return (
    <Page title="Analytics">
      <Segmented<Report["period"]> label="Period" value={period} onChange={(v) => set({ period: v })} options={[{ value: "week", label: "Week" }, { value: "month", label: "Month" }, { value: "quarter", label: "Quarter" }]} />
      <Load q={q}>{(a) => <Body a={a} />}</Load>
    </Page>
  );
}

function Body({ a }: { a: Report }) {
  const none = "Nothing recorded in this period.";
  const mix = a.assisted_vs_independent;
  const work = mix.assisted + mix.independent + mix.unknown;
  return (
    <>
      <p className="observation">
        {fmtDay(a.from)} to {fmtDay(a.to, true)}, compared with {fmtDay(a.previous_from)} to {fmtDay(a.previous_to)}. Active on {a.research_consistency.active_days} of {plural(a.research_consistency.days, "day")}.
      </p>
      <dl className="facts">
        <div>
          <dt>Selected curriculum covered (explored or above)</dt>
          <dd>
            {a.curriculum.explored_or_above} of {a.curriculum.selected} concepts
            {a.curriculum.selected > 0 && ` (${fmtPct(a.curriculum.explored_or_above / a.curriculum.selected)})`}
          </dd>
        </div>
        <div>
          <dt>Curriculum demonstrated</dt>
          <dd>
            {a.curriculum.demonstrated} of {a.curriculum.selected}
          </dd>
        </div>
        <div>
          <dt>Practical versus theoretical</dt>
          <dd>
            {a.practical_vs_theoretical.practical} practical, {a.practical_vs_theoretical.theoretical} theoretical
          </dd>
        </div>
        <div>
          <dt>Activities with AI help</dt>
          <dd>
            {mix.assisted} of {work} ({mix.independent} without, {mix.unknown} not said)
          </dd>
        </div>
      </dl>
      <div className="below">
        <Ranked title="Most researched topics" empty={none} rows={a.top_topics.map((t) => ({ key: t.concept.slug, label: <Link to={`/me/knowledge/${t.concept.slug}`}>{t.concept.name}</Link>, count: t.count, previous: t.previous }))} />
        <Ranked title="Most discussed technologies" empty={none} rows={a.top_technologies.map((t) => ({ key: t.name, label: t.name, count: t.count, previous: t.previous }))} />
        <Ranked title="Most used AI models" empty={none} rows={a.top_models.map((t) => ({ key: `${t.origin}-${t.model}`, label: t.model, count: t.conversations, previous: t.previous }))} />
        <Section title="Most common questions">
          {a.common_questions.length ? (
            <ul className="lines">
              {a.common_questions.map((c) => (
                <li key={c.text}>
                  {c.text} <span className="small muted">{plural(c.count, "time")}</span>
                  {c.concept && (
                    <>
                      {" "}
                      <Link to={`/me/knowledge/${c.concept.slug}`}>{c.concept.name}</Link>
                    </>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No repeated questions in this period.</Empty>
          )}
        </Section>
        <Section title="Most active projects">
          {a.active_projects.length ? (
            <Bars caption="Activities per project" rows={a.active_projects.map((p) => ({ key: p.project.id, label: p.project.name, value: p.activities }))} />
          ) : (
            <Empty>{none}</Empty>
          )}
        </Section>
        <Section title="Strongest domains">
          {a.strongest_domains.length ? (
            <Bars caption="Demonstrated concepts per domain" rows={a.strongest_domains.map((d) => ({ key: d.domain, label: domain(d.domain), value: d.demonstrated, text: `${d.demonstrated} of ${d.of} demonstrated` }))} />
          ) : (
            <Empty>No demonstrated concepts yet.</Empty>
          )}
        </Section>
        <Section title="Least explored domains">
          {a.least_explored.length ? (
            <Bars caption="Unexplored concepts per domain" rows={a.least_explored.map((d) => ({ key: d.domain, label: domain(d.domain), value: d.unexplored, text: `${d.unexplored} of ${d.of} unexplored` }))} />
          ) : (
            <Empty>{none}</Empty>
          )}
        </Section>
        <Section title="Changing interests">
          {a.interests.rising.length + a.interests.falling.length ? (
            <ul className="lines">
              {a.interests.rising.map((i) => (
                <li key={i.concept.slug}>
                  Rising: <Link to={`/me/knowledge/${i.concept.slug}`}>{i.concept.name}</Link> <span className="mono small">+{i.delta}</span>
                </li>
              ))}
              {a.interests.falling.map((i) => (
                <li key={i.concept.slug}>
                  Falling: <Link to={`/me/knowledge/${i.concept.slug}`}>{i.concept.name}</Link> <span className="mono small">{i.delta}</span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No change between the two periods.</Empty>
          )}
        </Section>
      </div>
      <Section title="Knowledge growth by domain">
        {a.growth_by_domain.length ? (
          <Scroller label="Knowledge growth by domain">
            <table>
              <thead>
                <tr>
                  <th scope="col">Domain</th>
                  <th scope="col" className="num">Explored or above, before</th>
                  <th scope="col" className="num">After</th>
                  <th scope="col" className="num">{statusLabel.verified}, after</th>
                </tr>
              </thead>
              <tbody>
                {a.growth_by_domain.map((g) => (
                  <tr key={g.domain}>
                    <th scope="row">{domain(g.domain)}</th>
                    <td className="num">{sum(g.before, EXPLORED)}</td>
                    <td className="num">{sum(g.after, EXPLORED)}</td>
                    <td className="num">{g.after.verified ?? 0}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroller>
        ) : (
          <Empty>{none}</Empty>
        )}
      </Section>
      <Section title="Milestones">
        {a.milestones.length ? (
          <ol className="timeline">
            {a.milestones.map((m, i) => (
              <li key={`${m.at}-${i}`}>
                <time className="mono" dateTime={m.at}>
                  {fmtDay(m.at)}
                </time>
                <span>{m.ref ? <Link to={m.ref.route}>{m.title}</Link> : m.title}</span>
              </li>
            ))}
          </ol>
        ) : (
          <Empty>No milestones in this period. They mark first demonstrations and finished work.</Empty>
        )}
      </Section>
    </>
  );
}
