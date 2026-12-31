// Me: this week with denominators, the year, and what is still open.
import { addDays, domainLabel, fmtDay, fmtMinutes, fmtPct, plural, today, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, navigate } from "../../lib/router";
import { openCapture } from "../../lib/shell";
import type { Activity, ActivityHistory, Analytics, DependencyReport, Gap, HeatmapDay, Page as List, Project } from "../../lib/types";
import { Heatmap } from "../../ui/charts";
import { Empty, Load, Page, Section } from "../../ui/ui";
import { Caveats, sharedCaveats } from "./gaps";

export function ActivityLine({ a }: { a: Activity }) {
  return (
    <li>
      <span className="mono small muted">{fmtDay(a.day)}</span> <span className="small muted">{words(a.kind)}</span> {a.title}
      {a.minutes ? <span className="mono small muted"> {fmtMinutes(a.minutes)}</span> : null}
    </li>
  );
}

export function Overview() {
  const to = today();
  const week = useApi<ActivityHistory>("/activity/history", { period: "week", anchor: to });
  const analytics = useApi<Analytics>("/analytics", { period: "week" });
  const heat = useApi<HeatmapDay[]>("/activity/heatmap", { from: addDays(to, -370), to });
  const recent = useApi<List<Activity>>("/activities", { limit: 8 });
  const problems = useApi<List<Activity>>("/activities", { kind: "problem", limit: 50 });
  const unfinished = useApi<List<Activity>>("/activities", { kind: "unfinished", limit: 50 });
  const gaps = useApi<Gap[]>("/knowledge/gaps");
  const use = useApi<DependencyReport>("/dependency", { from: addDays(to, -29), to });
  const projects = useApi<List<Project>>("/projects", { limit: 100 });
  const open = [...(problems.data?.items ?? []), ...(unfinished.data?.items ?? [])].filter((a) => a.state !== "done");

  return (
    <Page
      title="Your record"
      actions={
        <>
          <button type="button" className="btn btn-primary" onClick={() => openCapture("activity")}>
            Log activity
          </button>
          <Link to="/me/import" className="btn">
            Import conversations
          </Link>
        </>
      }
    >
      <Section title="This week" more={{ to: "/me/analytics", label: "Compare weeks" }}>
        <Load q={week} lines={2}>
          {(w) => (
            <p className="observation">
              Active on {w.totals.active_days} of {w.totals.days} days. {plural(w.totals.count, "activity", "activities")}, {fmtMinutes(w.totals.minutes)} recorded.
            </p>
          )}
        </Load>
        {analytics.data && (
          <dl className="facts">
            <div>
              <dt>Curriculum explored or above</dt>
              <dd>
                {analytics.data.curriculum.explored_or_above} of {analytics.data.curriculum.selected} selected concepts
              </dd>
            </div>
            <div>
              <dt>Demonstrated</dt>
              <dd>
                {analytics.data.curriculum.demonstrated} of {analytics.data.curriculum.selected}
              </dd>
            </div>
            <div>
              <dt>Work recorded with AI help</dt>
              <dd>
                {analytics.data.assisted_vs_independent.assisted} of {analytics.data.assisted_vs_independent.assisted + analytics.data.assisted_vs_independent.independent + analytics.data.assisted_vs_independent.unknown} activities
              </dd>
            </div>
            <div>
              <dt>Practical versus theoretical</dt>
              <dd>
                {analytics.data.practical_vs_theoretical.practical} practical, {analytics.data.practical_vs_theoretical.theoretical} theoretical
              </dd>
            </div>
          </dl>
        )}
      </Section>

      <Section title="The last year">
        <Load q={heat} lines={3}>
          {(days) => <Heatmap days={days} to={to} onSelect={(day) => navigate(`/me/activity?period=day&anchor=${day}`)} />}
        </Load>
      </Section>

      <div className="below">
        <Section title="Recent activity" more={{ to: "/me/activity", label: "All activity" }}>
          <Load q={recent} empty={(d) => !d.items.length} emptyView={<Empty>Nothing logged yet. Press n to record what you worked on.</Empty>}>
            {(d) => (
              <ul className="lines">
                {d.items.map((a) => (
                  <ActivityLine key={a.id} a={a} />
                ))}
              </ul>
            )}
          </Load>
        </Section>
        <Section title="Open problems and unfinished" count={open.length}>
          <Load q={problems} empty={() => !open.length} emptyView={<Empty>Nothing open. Activities of kind problem or unfinished stay here until marked done.</Empty>}>
            {() => (
              <ul className="lines">
                {open.slice(0, 8).map((a) => (
                  <ActivityLine key={a.id} a={a} />
                ))}
              </ul>
            )}
          </Load>
        </Section>
        <Section title="Knowledge gaps" more={{ to: "/me/gaps", label: "All gaps" }}>
          <Load q={gaps} empty={(d) => !d.length} emptyView={<Empty>No gaps yet. They are worked out from conversations, projects and experiments.</Empty>}>
            {(d) => {
              const shown = d.slice(0, 3);
              const shared = sharedCaveats(shown);
              return (
                <>
                  <ul className="ledger">
                    {shown.map((g) => (
                      <li key={g.id} className="entry">
                        <p className="entry-meta">
                          <span>{g.concept?.name ?? (g.domain ? domainLabel[g.domain] : words(g.kind))}</span>
                        </p>
                        <p>{g.sentence}</p>
                        {!shared && <Caveats items={g.caveats} />}
                      </li>
                    ))}
                  </ul>
                  <Caveats items={shared ?? []} />
                </>
              );
            }}
          </Load>
        </Section>
        <Section title="AI use, last 30 days" more={{ to: "/me/ai-use", label: "Full report" }}>
          <Load q={use} empty={(d) => !d.conversations} emptyView={<Empty>No conversations imported in this period, so there is nothing to estimate.</Empty>}>
            {(d) => {
              const delegated = Object.values(d.delegated).reduce((n, v) => n + (v ?? 0), 0);
              const last = [...d.by_week].reverse().find((w) => w.independent_share !== null);
              return (
                <p>
                  {plural(d.conversations, "conversation")}, {plural(delegated, "delegated task")} and {plural(d.independent_decisions, "independent decision")}.
                  {last?.independent_share != null && ` Independent share in the latest week: ${fmtPct(last.independent_share)} (estimate).`}
                </p>
              );
            }}
          </Load>
        </Section>
        <Section title="Active projects" more={{ to: "/me/projects", label: "All projects" }}>
          <Load q={projects} empty={(d) => !d.items.some((p) => p.status === "active")} emptyView={<Empty>No active projects. Add one to connect AI news to your work.</Empty>}>
            {(d) => (
              <ul className="lines">
                {d.items
                  .filter((p) => p.status === "active")
                  .map((p) => (
                    <li key={p.id}>
                      <Link to={`/me/projects/${p.id}`}>{p.name}</Link>
                      <span className="small muted"> {[p.stage, p.open_problems ? plural(p.open_problems, "open problem") : ""].filter(Boolean).join(" · ")}</span>
                    </li>
                  ))}
              </ul>
            )}
          </Load>
        </Section>
      </div>
    </Page>
  );
}
