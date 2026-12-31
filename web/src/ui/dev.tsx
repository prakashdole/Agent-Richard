// One ledger entry for a development, and the marks that act on it.
import { Bookmark, Check, Compass, EyeOff } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { errorText, post } from "../lib/api";
import { fmtAgo, kindLabel, now, plural, words } from "../lib/format";
import { invalidate, patchCached } from "../lib/query";
import { Link } from "../lib/router";
import { usePreviousVisit } from "../lib/visit";
import type { DevelopmentSummary, Marks } from "../lib/types";
import { Evidence, Levels, toast } from "./ui";

export type MarkPatch = Partial<{ saved: boolean; seen: boolean; explored: boolean; hidden: boolean }>;

export async function mark(entityType: string, entityId: string, change: MarkPatch) {
  const stamp = now().toISOString();
  const optimistic: Partial<Marks> = {};
  if (change.saved !== undefined) optimistic.saved = change.saved;
  if (change.hidden !== undefined) optimistic.hidden = change.hidden;
  if (change.seen !== undefined) optimistic.seen_at = change.seen ? stamp : null;
  if (change.explored !== undefined) optimistic.explored_at = change.explored ? stamp : null;
  patchCached(
    (o) => o.id === entityId && typeof o.marks === "object",
    (o) => ({ ...o, marks: { ...(o.marks as Marks), ...optimistic } }),
  );
  try {
    await post<Marks>("/marks", { entity_type: entityType, entity_id: entityId, ...change });
    // Counts and "what you missed" depend on marks.
    invalidate("/home", "/connect", "/briefing");
  } catch (error) {
    toast(`Not saved. ${errorText(error)}`, { error: true });
    invalidate();
  }
}

export function toggleHidden(dev: DevelopmentSummary) {
  const hidden = !dev.marks.hidden;
  void mark("development", dev.id, { hidden });
  if (hidden) toast("Hidden.", { undo: () => void mark("development", dev.id, { hidden: false }) });
}

export function MarkButtons({ dev }: { dev: DevelopmentSummary }) {
  const { saved, seen_at, explored_at, hidden } = dev.marks;
  return (
    <div className="marks" role="group" aria-label={`Actions for ${dev.title}`}>
      <button type="button" data-action="save" aria-pressed={saved} onClick={() => void mark("development", dev.id, { saved: !saved })}>
        <Bookmark size={14} aria-hidden="true" />
        {saved ? "Saved" : "Save"}
      </button>
      <button type="button" data-action="seen" aria-pressed={!!seen_at} onClick={() => void mark("development", dev.id, { seen: !seen_at })}>
        <Check size={14} aria-hidden="true" />
        Seen
      </button>
      <button type="button" data-action="explored" aria-pressed={!!explored_at} onClick={() => void mark("development", dev.id, { explored: !explored_at })}>
        <Compass size={14} aria-hidden="true" />
        Explored
      </button>
      <button type="button" data-action="hide" aria-pressed={hidden} onClick={() => toggleHidden(dev)}>
        <EyeOff size={14} aria-hidden="true" />
        {hidden ? "Unhide" : "Hide"}
      </button>
    </div>
  );
}

export function sourceLine(dev: DevelopmentSummary) {
  const more = dev.source_count - 1;
  return `${dev.primary_source}${more > 0 ? ` and ${plural(more, "other source")}` : ""}`;
}

// Highlighted titles sweep in the first time they are shown, then stay still.
const swept = new Set<string>();
function useSweep(id: string, isNew: boolean) {
  const [first] = useState(() => isNew && !swept.has(id));
  useEffect(() => {
    if (isNew) swept.add(id);
  }, [id, isNew]);
  return isNew ? (first ? "hl sweep" : "hl") : undefined;
}

export function DevEntry({ dev, reason, extra, compact, actions = true, id, selected, feed = false }: { dev: DevelopmentSummary; reason?: ReactNode; extra?: ReactNode; compact?: boolean; actions?: boolean; id?: string; selected?: boolean; feed?: boolean }) {
  const why = reason ?? dev.top_reasons[0];
  // Only feeds mark what is new: where everything is new (Today, briefings), a highlight points nowhere.
  // Nor on a first visit: there is no last visit for anything to be newer than.
  const visitedBefore = !!usePreviousVisit();
  const isNew = feed && visitedBefore && dev.is_new_since_visit;
  const highlight = useSweep(dev.id, isNew);
  return (
    <article className="entry" id={id} data-dev={dev.id} data-new={isNew || undefined} data-read={!!dev.marks.seen_at || undefined} data-selected={selected || undefined}>
      <p className="entry-meta">
        <time dateTime={dev.published_at ?? dev.first_seen_at}>{fmtAgo(dev.published_at ?? dev.first_seen_at)}</time>
        <span>{kindLabel[dev.kind] ?? words(dev.kind)}</span>
        <span>{sourceLine(dev)}</span>
        {dev.is_breaking && <span className="breaking">Breaking</span>}
        {isNew && <span className="sr-only">New since your last visit</span>}
      </p>
      <h3>
        <Link to={`/ai/d/${dev.id}`}>
          <span className={highlight}>{dev.title}</span>
        </Link>
      </h3>
      {!compact && dev.summary && <p className="entry-summary">{dev.summary}</p>}
      {why && <p className="entry-why">{why}</p>}
      <div className="entry-foot">
        <Evidence value={dev.evidence} label={dev.evidence_label} />
        <Levels global={dev.global_level} personal={dev.personal_level} />
        {dev.subkinds.filter((s) => (s === "rumour" || s === "leak") && s !== dev.evidence).map((s) => (
          <span key={s} className="evidence ev-rumour">{words(s)}</span>
        ))}
        {feed && dev.kind === "social" && dev.sentiment !== "unknown" && <span className="muted">Sentiment (estimate): {dev.sentiment}</span>}
        {actions && <MarkButtons dev={dev} />}
      </div>
      {extra}
    </article>
  );
}
