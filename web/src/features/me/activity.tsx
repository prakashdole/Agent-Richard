// Activity history: log, edit, delete; day, week and month; productive and inactive days.
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { del } from "../../lib/api";
import { addDays, fmtDay, fmtMinutes, plural, today, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import type { Activity as Item, ActivityHistory, Page as List, Project } from "../../lib/types";
import { Bars } from "../../ui/charts";
import { ConfirmButton, Empty, Load, Page, SearchBox, Section, Segmented, Select, useAction } from "../../ui/ui";
import { ACTIVITY_KINDS, ActivityForm, refreshPersonal } from "./forms";

type Period = "day" | "week" | "month";

const shift = (anchor: string, period: Period, direction: 1 | -1) => {
  if (period === "day") return addDays(anchor, direction);
  if (period === "week") return addDays(anchor, 7 * direction);
  const d = new Date(`${anchor.slice(0, 7)}-15T12:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() + direction);
  return d.toISOString().slice(0, 10);
};

export function Activity() {
  const [filters, set] = useFilters();
  const period = (filters.get("period") as Period) || "week";
  const anchor = filters.get("anchor") || today();
  const kind = filters.get("kind") ?? "";
  const project = filters.get("project") ?? "";
  const q = filters.get("q") ?? "";
  // A kind or text filter searches all time; otherwise the list follows the period.
  const everything = !!(kind || project || q);
  const history = useApi<ActivityHistory>("/activity/history", { period, anchor });
  const projects = useApi<List<Project>>("/projects", { limit: 200 });
  const list = useApi<List<Item>>(everything || history.data ? "/activities" : null, everything ? { kind, project, q, limit: 200 } : { from: history.data?.from, to: history.data?.to, limit: 200 });
  const [adding, setAdding] = useState(false);
  const h = history.data;

  return (
    <Page
      title="Activity"
      actions={
        <button type="button" className="btn btn-primary" aria-expanded={adding} onClick={() => setAdding(!adding)}>
          {adding ? "Close form" : "Log activity"}
        </button>
      }
    >
      {adding && <ActivityForm onDone={() => setAdding(false)} />}

      <div className="filters">
        <Segmented<Period> label="Period" value={period} onChange={(v) => set({ period: v })} options={[{ value: "day", label: "Day" }, { value: "week", label: "Week" }, { value: "month", label: "Month" }]} />
        <div className="row">
          <button type="button" className="icon-btn" aria-label={`Previous ${period}`} onClick={() => set({ anchor: shift(anchor, period, -1) })}>
            <ChevronLeft size={18} aria-hidden="true" />
          </button>
          <span className="mono">{h ? (h.from === h.to ? fmtDay(h.from, true) : `${fmtDay(h.from)} to ${fmtDay(h.to, true)}`) : fmtDay(anchor)}</span>
          <button type="button" className="icon-btn" aria-label={`Next ${period}`} disabled={!!h && h.to >= today()} onClick={() => set({ anchor: shift(anchor, period, 1) })}>
            <ChevronRight size={18} aria-hidden="true" />
          </button>
        </div>
        <Select label="Kind" value={kind} onChange={(v) => set({ kind: v })} all="Any kind" options={ACTIVITY_KINDS.map((k): [string, string] => [k, words(k)])} />
        <Select label="Project" value={project} onChange={(v) => set({ project: v })} all="Any project" options={(projects.data?.items ?? []).map((p): [string, string] => [p.id, p.name])} />
        <SearchBox label="Text" value={q} onCommit={(v) => set({ q: v })} />
      </div>

      <Load q={history} lines={3}>
        {(d) => (
          <>
            <p className="observation">
              {plural(d.totals.count, "activity", "activities")}, {fmtMinutes(d.totals.minutes)}. {d.totals.active_days} active and {d.totals.inactive_days} inactive of {plural(d.totals.days, "day")}.
            </p>
            {d.totals.count > 0 && (
              <div className="below">
                <Section title="Time and count by kind">
                  <Bars caption="Activities by kind" rows={Object.entries(d.totals.by_kind).map(([k, n]) => ({ key: k, label: words(k), value: n ?? 0, text: `${n} · ${fmtMinutes(d.items.filter((a) => a.kind === k).reduce((s, a) => s + (a.minutes ?? 0), 0))}` }))} />
                </Section>
                {d.buckets.length > 1 && (
                  <Section title={d.period === "month" ? "Across the month" : "Across the period"}>
                    <Bars caption="Activities per day" rows={d.buckets.map((b) => ({ key: b.from, label: b.from === b.to ? fmtDay(b.from) : `${fmtDay(b.from)} to ${fmtDay(b.to)}`, value: b.count, text: b.count ? `${b.count} · ${fmtMinutes(b.minutes)}` : b.from > today() ? "not yet" : "inactive" }))} />
                  </Section>
                )}
              </div>
            )}
          </>
        )}
      </Load>

      <Section title={everything ? "Matching activity, all time" : "Activity in this period"} count={list.data?.items.length}>
        <Load q={list} empty={(d) => !d.items.length} emptyView={<Empty>{everything ? "Nothing matches these filters." : "An inactive period. Log activity, or move to an earlier one."}</Empty>}>
          {(d) => (
            <ul className="ledger">
              {d.items.map((a) => (
                <Row key={a.id} a={a} />
              ))}
            </ul>
          )}
        </Load>
      </Section>
    </Page>
  );
}

function Row({ a }: { a: Item }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();
  return (
    <li className="entry">
      <p className="entry-meta">
        <time dateTime={a.day}>{fmtDay(a.day)}</time>
        <span>{words(a.kind)}</span>
        {a.minutes !== null && <span>{fmtMinutes(a.minutes)}</span>}
        {a.project && <Link to={`/me/projects/${a.project.id}`}>{a.project.name}</Link>}
        {a.ai_assisted !== "unknown" && <span>AI help: {a.ai_assisted}</span>}
        {a.state && <span>{words(a.state)}</span>}
        {a.source !== "manual" && a.source_ref && <Link to={a.source_ref.route}>from {a.source}</Link>}
      </p>
      <h3>{a.title}</h3>
      {a.details && <p className="entry-summary">{a.details}</p>}
      {a.concepts.length > 0 && (
        <p className="chips">
          {a.concepts.map((c) => (
            <Link key={c.slug} to={`/me/knowledge/${c.slug}`}>
              {c.name}
            </Link>
          ))}
        </p>
      )}
      <div className="row">
        <button type="button" className="btn btn-quiet" aria-expanded={editing} onClick={() => setEditing(!editing)}>
          {editing ? "Cancel edit" : "Edit"}
        </button>
        <ConfirmButton label="Delete" confirm="Delete this activity?" disabled={action.busy} onConfirm={() => void action.run(() => del(`/activities/${a.id}`), "Activity deleted.").then(refreshPersonal)} />
      </div>
      {editing && <ActivityForm initial={a} onDone={() => setEditing(false)} />}
    </li>
  );
}
