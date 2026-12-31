// The intelligence feed: filters in the URL, two kinds of importance, keyboard triage.
import { useEffect, useLayoutEffect, useState, type ReactNode } from "react";
import { dayOf, domainLabel, fmtDateTime, kindLabel, plural } from "../../lib/format";
import type { Params } from "../../lib/api";
import { useApi } from "../../lib/query";
import { useFilters } from "../../lib/router";
import { openCapture } from "../../lib/shell";
import { usePreviousVisit } from "../../lib/visit";
import { asList, type Company, type ConceptSummary, type DevelopmentSummary, type Home, type Listish, type Page as List, type SourceStatus } from "../../lib/types";
import { DevEntry } from "../../ui/dev";
import { Empty, Load, Page, SearchBox, Segmented, Select, useNarrow } from "../../ui/ui";

// Extra pages opened per filter set, kept so Back lands on the same rows.
const opened = new Map<string, string[]>();

// Where each entry sat before a re-sort, so it can be seen moving to its new place.
let before = new Map<string, number>();
const rememberPositions = () => {
  before = new Map([...document.querySelectorAll<HTMLElement>("[data-feed] article[data-dev]")].map((e) => [e.dataset.dev!, e.getBoundingClientRect().top]));
};
function reorder() {
  if (!before.size) return;
  const entries = [...document.querySelectorAll<HTMLElement>("[data-feed] article[data-dev]")];
  if (!entries.length) return;
  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    for (const entry of entries) {
      const was = before.get(entry.dataset.dev!);
      const moved = was === undefined ? 0 : was - entry.getBoundingClientRect().top;
      if (moved && Math.abs(moved) < window.innerHeight * 2) entry.animate([{ transform: `translateY(${moved}px)` }, { transform: "none" }], { duration: 260, easing: "ease-out" });
    }
  }
  before = new Map();
}

function Rows({ params, cursor, showHidden, onMore, first, empty }: { params: Params; cursor: string; showHidden: boolean; onMore?: (cursor: string) => void; first: boolean; empty: ReactNode }) {
  const q = useApi<List<DevelopmentSummary>>("/intel/developments", { ...params, cursor, limit: 40 });
  const ids = q.data?.items.map((i) => i.id).join();
  useLayoutEffect(() => {
    if (first) reorder();
  }, [ids, first]);
  return (
    <Load q={q} lines={6} empty={(d) => first && !d.items.some((i) => showHidden || !i.marks.hidden)} emptyView={empty}>
      {(d) => (
        <>
          {first && d.total !== null && <p className="small muted">{plural(d.total, "development")}</p>}
          <div className="ledger">
            {d.items
              .filter((i) => showHidden || !i.marks.hidden)
              .map((i) => (
                <DevEntry key={i.id} dev={i} feed />
              ))}
          </div>
          {onMore && d.next_cursor && (
            <button type="button" className="btn more-btn" onClick={() => onMore(d.next_cursor!)}>
              Load more
            </button>
          )}
        </>
      )}
    </Load>
  );
}

export function DevList({ params, empty, showHidden = false }: { params: Params; empty: ReactNode; showHidden?: boolean }) {
  const key = JSON.stringify(params);
  const [cursors, setCursors] = useState<string[]>(() => opened.get(key) ?? []);
  useEffect(() => setCursors(opened.get(key) ?? []), [key]);
  useTriage();
  const more = (c: string) => {
    const next = [...cursors, c];
    opened.set(key, next);
    setCursors(next);
  };
  return (
    <div data-feed>
      {["", ...cursors].map((cursor, i) => (
        <Rows key={`${key}${cursor}`} params={params} cursor={cursor} first={i === 0} showHidden={showHidden} empty={empty} onMore={i === cursors.length ? more : undefined} />
      ))}
    </div>
  );
}

/** j and k move between entries; s, e, x and h act on the focused one. Enter is the link itself. */
function useTriage() {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (event.metaKey || event.ctrlKey || event.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) || document.querySelector("dialog[open]")) return;
      const entries = [...document.querySelectorAll<HTMLElement>("[data-feed] article.entry")];
      if (!entries.length) return;
      const at = entries.findIndex((e) => e.contains(document.activeElement));
      const focus = (i: number) => {
        const link = entries[Math.max(0, Math.min(entries.length - 1, i))]?.querySelector<HTMLAnchorElement>("h3 a");
        link?.focus();
        link?.closest("article")?.scrollIntoView({ block: "nearest" });
      };
      const action = ({ s: "save", e: "explored", x: "seen", h: "hide" } as Record<string, string>)[event.key];
      if (event.key === "j") focus(at + 1);
      else if (event.key === "k") focus(at < 0 ? 0 : at - 1);
      else if (action && at >= 0) {
        const button = entries[at].querySelector<HTMLButtonElement>(`[data-action="${action}"]`);
        // Move on before the hidden entry disappears, so focus is not lost.
        if (action === "hide") focus(at === entries.length - 1 ? at - 1 : at + 1);
        button?.click();
      } else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

const EVIDENCE: [string, string][] = [
  ["independent_test", "Independently tested"],
  ["author_report", "Reported by author"],
  ["demo_only", "Demo only"],
  ["disputed", "Disputed"],
  ["unverified", "Unverified"],
  ["rumour", "Rumour or leak"],
];

export const TRIAGE_HINT = (
  <p className="small muted keys-hint">
    <kbd>j</kbd> <kbd>k</kbd> move, <kbd>Enter</kbd> open, <kbd>s</kbd> save, <kbd>e</kbd> explored, <kbd>x</kbd> seen, <kbd>h</kbd> hide
  </p>
);

/** The filter behind Today's counts, named and removable. */
function SinceFilter({ onRemove }: { onRemove: () => void }) {
  const previous = usePreviousVisit();
  // On a first visit there is no last visit to name; /home knows where Today's window starts.
  const home = useApi<Home>(previous ? null : "/home");
  const from = home.data?.since.window_from;
  const label = previous ? "New since your last visit" : from ? `Since ${fmtDateTime(from)}` : "Recent";
  return (
    <p className="active-filter">
      <span className="chip">
        {label}
        <button type="button" className="chip-remove" aria-label={`Remove filter: ${label}`} onClick={onRemove}>
          ×
        </button>
      </span>
    </p>
  );
}

export function Feed() {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const sort = f("sort") || "relevance";
  const sources = useApi<Listish<SourceStatus>>("/sources");
  const companies = useApi<Listish<Company>>("/intel/companies", { limit: 200 });
  const concepts = useApi<List<ConceptSummary>>("/knowledge/concepts", { limit: 500 });
  const params: Params = {
    sort,
    q: f("q"),
    kind: f("kind"),
    topic: f("topic"),
    source: f("source"),
    company: f("company"),
    model: f("model"),
    evidence: f("evidence"),
    from: f("from"),
    to: f("to"),
    saved: f("saved") === "1",
    include_hidden: f("include_hidden") === "1",
    new_since_visit: f("new_since_visit") === "1",
  };
  const filtered = Object.entries(params).some(([k, v]) => k !== "sort" && v);
  const narrow = useNarrow();
  const tucked = ["source", "company", "model", "evidence", "from", "to", "topic", ...(narrow ? ["kind", "q", "saved", "include_hidden"] : [])];
  const more = tucked.filter((k) => f(k)).length;
  // Shown beside the sort control on wide screens, inside "More filters" on a phone.
  const basics = (
    <>
      <Select label="Kind" value={f("kind")} onChange={(kind) => set({ kind })} all="All kinds" options={Object.entries(kindLabel)} />
      <SearchBox label="Text" value={f("q")} onCommit={(q) => set({ q })} />
      <label className="check">
        <input type="checkbox" checked={f("saved") === "1"} onChange={(e) => set({ saved: e.target.checked ? "1" : null })} /> Saved only
      </label>
      <label className="check">
        <input type="checkbox" checked={f("include_hidden") === "1"} onChange={(e) => set({ include_hidden: e.target.checked ? "1" : null })} /> Show hidden
      </label>
    </>
  );

  return (
    <Page
      title="AI intelligence"
      actions={
        <button type="button" className="btn" onClick={() => openCapture("link")}>
          Add a link
        </button>
      }
    >
      <div className="filters">
        <Segmented
          label="Sort"
          value={sort}
          onChange={(v) => {
            rememberPositions();
            set({ sort: v });
          }}
          options={[
            { value: "relevance", label: "For you" },
            { value: "importance", label: "For the industry" },
            { value: "newest", label: "Newest" },
          ]}
        />
        {!narrow && basics}
      </div>
      <details className="more-filters" open={!narrow && more > 0}>
        <summary>More filters{more ? ` (${more} on)` : ""}</summary>
        <div className="filters">
          {narrow && basics}
          <label className="field field-inline">
            <span className="field-label">From</span>
            <input type="date" value={dayOf(f("from"))} onChange={(e) => set({ from: e.target.value })} />
          </label>
          <label className="field field-inline">
            <span className="field-label">To</span>
            <input type="date" value={dayOf(f("to"))} onChange={(e) => set({ to: e.target.value })} />
          </label>
          <Select label="Topic" value={f("topic")} onChange={(topic) => set({ topic })} all="Any topic" options={(concepts.data?.items ?? []).map((c): [string, string] => [c.slug, `${c.name} (${domainLabel[c.domain] ?? c.domain})`])} />
          <Select label="Source" value={f("source")} onChange={(source) => set({ source })} all="Any source" options={asList(sources.data).map((s): [string, string] => [s.id, s.name])} />
          <Select label="Company" value={f("company")} onChange={(company) => set({ company })} all="Any company" options={asList(companies.data).map((c): [string, string] => [c.id, c.name])} />
          <SearchBox label="Model" value={f("model")} onCommit={(model) => set({ model })} />
          <Select label="Evidence" value={f("evidence")} onChange={(evidence) => set({ evidence })} all="Any evidence" options={EVIDENCE} />
          {filtered && (
            <button type="button" className="linkish" onClick={() => set({ q: null, kind: null, topic: null, source: null, company: null, model: null, evidence: null, from: null, to: null, saved: null, include_hidden: null, new_since_visit: null })}>
              Clear filters
            </button>
          )}
        </div>
      </details>
      {f("new_since_visit") === "1" && <SinceFilter onRemove={() => set({ new_since_visit: null })} />}
      {TRIAGE_HINT}
      <DevList
        params={params}
        showHidden={f("include_hidden") === "1"}
        empty={<Empty>{filtered ? "Nothing matches these filters." : "The feed is empty. Developments arrive when sources refresh, or when you add a link."}</Empty>}
      />
    </Page>
  );
}
