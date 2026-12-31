// Technology radar: first appearance, weekly activity and whether evidence supports the interest.
import { fmtDay, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link } from "../../lib/router";
import { asList, type Listish, type Technology } from "../../lib/types";
import { Sparkline } from "../../ui/charts";
import { Empty, External, Load, Page, Scroller, Section, show } from "../../ui/ui";
import { PaperRow } from "./papers";

const total = (w: Technology["series"][number]) => w.papers + w.discussions + w.repos;
const verdict = { supported: "Evidence supports it", mixed: "Evidence is mixed", unsupported: "Evidence does not support it", unknown: "Not enough evidence" };

export function Radar() {
  const q = useApi<Listish<Technology>>("/intel/technologies", { limit: 200 });
  return (
    <Page title="Technology radar" meta="Interest is counted per week from papers, discussions and repositories.">
      <Load q={q} empty={(d) => !asList(d).length} emptyView={<Empty>No technologies are tracked yet. Signals build up over weeks of refreshes.</Empty>}>
        {(d) => (
          <Scroller label="Emerging technologies">
            <table>
              <thead>
                <tr>
                  <th scope="col">Technology</th>
                  <th scope="col">Trend</th>
                  <th scope="col">Weekly signals</th>
                  <th scope="col">First seen</th>
                  <th scope="col">Organisations</th>
                  <th scope="col">Evidence versus hype</th>
                </tr>
              </thead>
              <tbody>
                {asList(d).map((t) => (
                  <tr key={t.id}>
                    <th scope="row">
                      <Link to={`/ai/radar/${t.id}`}>{t.name}</Link>
                    </th>
                    <td>{words(t.trend)}</td>
                    <td>
                      <Sparkline values={t.series.map(total)} label={`${t.name} weekly signals`} />
                    </td>
                    <td className="mono">{show(t.first_seen_at, (v) => fmtDay(v))}</td>
                    <td>{t.orgs.slice(0, 3).join(", ") || <span className="muted">unknown</span>}</td>
                    <td>{verdict[t.evidence_vs_hype]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroller>
        )}
      </Load>
    </Page>
  );
}

export function TechnologyView({ id }: { id: string }) {
  const q = useApi<Technology>(`/intel/technologies/${id}`);
  const t = q.data;
  if (!t)
    return (
      <Page title="Technology">
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  return (
    <Page title={t.name} meta={[words(t.trend), t.first_seen_at && `first seen ${fmtDay(t.first_seen_at, true)}`].filter(Boolean).join(" · ")}>
      <p className="observation">
        {verdict[t.evidence_vs_hype]}. {t.evidence_reason}
      </p>
      <dl className="facts">
        <div>
          <dt>Your status</dt>
          <dd>{t.concept ? <Link to={`/me/knowledge/${t.concept.slug}`}>{words(t.concept.status)}</Link> : <span className="muted">not in your concept list</span>}</dd>
        </div>
        <div>
          <dt>Organisations working on it</dt>
          <dd>{t.orgs.join(", ") || <span className="muted">unknown</span>}</dd>
        </div>
        <div>
          <dt>Commercial adoption</dt>
          <dd>{show(t.adoption)}</dd>
        </div>
      </dl>
      <Section title="Activity by week">
        {t.series.length ? (
          <>
            <Sparkline values={t.series.map(total)} label="Total weekly signals" width={320} height={56} />
            <Scroller label="Weekly activity">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Week</th>
                    <th scope="col" className="num">Papers</th>
                    <th scope="col" className="num">Discussions</th>
                    <th scope="col" className="num">Repositories</th>
                  </tr>
                </thead>
                <tbody>
                  {[...t.series].reverse().map((w) => (
                    <tr key={w.week}>
                      <th scope="row">{w.week}</th>
                      <td className="num">{w.papers}</td>
                      <td className="num">{w.discussions}</td>
                      <td className="num">{w.repos}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Scroller>
          </>
        ) : (
          <Empty>No weekly signals recorded yet.</Empty>
        )}
      </Section>
      <Section title="Related papers">
        {t.papers.length ? (
          <ul className="ledger">
            {t.papers.map((p) => (
              <PaperRow key={p.id} p={p} />
            ))}
          </ul>
        ) : (
          <Empty>No related papers.</Empty>
        )}
      </Section>
      <Section title="Related repositories">
        {t.repos.length ? (
          <ul className="lines">
            {t.repos.map((r) => (
              <li key={r.id}>
                <Link to={`/ai/github/${r.id}`}>{r.id}</Link> <span className="small muted">{r.description}</span> <External url={r.url}>GitHub</External>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No related repositories.</Empty>
        )}
      </Section>
    </Page>
  );
}
