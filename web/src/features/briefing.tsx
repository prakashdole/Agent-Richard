// Daily and weekly briefings and the monthly summary: the same ledger, frozen to a period.
import { domainLabel, fmtDay, fmtMinutes, fmtNum, fmtUsd, kindLabel, plural, words } from "../lib/format";
import { useApi } from "../lib/query";
import { Link, navigate } from "../lib/router";
import type { Briefing as Data } from "../lib/types";
import { DevEntry } from "../ui/dev";
import { Empty, External, Load, Page, Scroller, Section, Segmented } from "../ui/ui";
import { ModelTable } from "./ai/models";
import { PaperRow } from "./ai/papers";

const TITLES: Record<string, string> = { day: "Daily briefing", week: "Weekly briefing", month: "Monthly summary" };

export function Briefing({ period }: { period: string }) {
  const valid = period in TITLES;
  const q = useApi<Data>(valid ? "/briefing" : null, { period });
  return (
    <Page title={TITLES[period] ?? "Briefing"}>
      <Segmented label="Period" value={period} onChange={(v) => navigate(`/briefing/${v}`)} options={[{ value: "day", label: "Day" }, { value: "week", label: "Week" }, { value: "month", label: "Month" }]} />
      {valid ? (
        <Load q={q} lines={8}>
          {(d) => <Body d={d} />}
        </Load>
      ) : (
        <Empty>Choose a day, week or month.</Empty>
      )}
    </Page>
  );
}

function Body({ d }: { d: Data }) {
  const h = d.personal.history;
  const counts = Object.entries(d.intel.by_kind).filter(([, n]) => n);
  return (
    <>
      <p className="observation">
        {fmtDay(d.from, true)}
        {d.from.slice(0, 10) !== d.to.slice(0, 10) && ` to ${fmtDay(d.to, true)}`}.{" "}
        {counts.length ? `${counts.map(([k, n]) => `${fmtNum(n!, 0)} ${(kindLabel[k] ?? words(k)).toLowerCase()}`).join(", ")}.` : "No developments in this period."}
      </p>
      <div className="spread spread-plain">
        <section className="spread-ai" aria-label="In AI">
          <Section title="Most important">
            {d.intel.top.length ? (
              <div className="ledger">
                {d.intel.top.map((x) => (
                  <DevEntry key={x.id} dev={x} />
                ))}
              </div>
            ) : (
              <Empty>Nothing important was recorded.</Empty>
            )}
          </Section>
        </section>
        <div className="gutter" aria-hidden="true" />
        <section className="spread-me" aria-label="In your work">
          <Section title="Your work">
            <p>
              {plural(h.totals.count, "activity", "activities")}, {fmtMinutes(h.totals.minutes)}, on {h.totals.active_days} of {plural(h.totals.days, "day")}.
            </p>
            {d.personal.progress.observation && <p className="observation">{d.personal.progress.observation}</p>}
            {h.items.length > 0 && (
              <ul className="lines">
                {h.items.slice(0, 10).map((a) => (
                  <li key={a.id}>
                    <span className="mono small muted">{fmtDay(a.day)}</span> {a.title}
                  </li>
                ))}
              </ul>
            )}
            <p>
              <Link to={`/me/activity?period=${d.period}`}>Full history</Link>
            </p>
          </Section>
        </section>
      </div>
      <Section title="What you missed">
        {d.missed.length ? (
          <table className="missed">
            <thead>
              <tr>
                <th scope="col">Development</th>
                <th scope="col">Your status</th>
              </tr>
            </thead>
            <tbody>
              {d.missed.map((m) => (
                <tr key={m.development.id}>
                  <th scope="row">
                    <Link to={`/ai/d/${m.development.id}`}>{m.development.title}</Link>
                    <small>
                      {m.reason}
                      {m.development.concepts[0] && ` (${domainLabel[m.development.concepts[0].domain] ?? m.development.concepts[0].domain})`}
                    </small>
                  </th>
                  <td>
                    <span className={`status status-${m.your_status}`}>{m.status_label}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <Empty>Nothing to report for this period.</Empty>
        )}
      </Section>
      <Section title="New models" count={d.intel.models.length}>
        {d.intel.models.length ? <ModelTable models={d.intel.models} label="New models" /> : <Empty>No new models in this period.</Empty>}
      </Section>
      <Section title="Price changes" count={d.intel.price_changes.length}>
        {d.intel.price_changes.length ? (
          <Scroller label="Price changes">
            <table>
              <thead>
                <tr>
                  <th scope="col">Model and provider</th>
                  <th scope="col" className="num">Was</th>
                  <th scope="col" className="num">Now</th>
                  <th scope="col">Source</th>
                </tr>
              </thead>
              <tbody>
                {d.intel.price_changes.map((c) => (
                  <tr key={`${c.key}-${c.observed_at}`}>
                    <th scope="row">
                      {c.model_name ?? "plan"}, {c.provider} ({words(c.kind).toLowerCase()})
                    </th>
                    <td className="num">{fmtUsd(c.old_price)}</td>
                    <td className="num">{fmtUsd(c.new_price)}</td>
                    <td>
                      <External url={c.source_url}>source</External>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroller>
        ) : (
          <Empty>No prices changed.</Empty>
        )}
      </Section>
      <Section title="Papers" count={d.intel.papers.length}>
        {d.intel.papers.length ? (
          <ul className="ledger">
            {d.intel.papers.map((p) => (
              <PaperRow key={p.id} p={p} />
            ))}
          </ul>
        ) : (
          <Empty>No papers in this period.</Empty>
        )}
      </Section>
    </>
  );
}
