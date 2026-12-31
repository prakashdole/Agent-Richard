// Library: saved papers, posts, repositories, books and notes with read status and annotations.
import { useState, type FormEvent } from "react";
import { del, patch } from "../../lib/api";
import { fmtDateTime, fmtDay, fmtPct, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import { openCapture } from "../../lib/shell";
import type { Page as List, Resource } from "../../lib/types";
import { ConfirmButton, Empty, External, Field, FormError, Load, Page, SearchBox, Segmented, Select, useAction } from "../../ui/ui";
import { refreshPersonal, RESOURCE_KINDS, resourceKindLabel } from "./forms";

export function Library() {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const q = useApi<List<Resource>>("/resources", { kind: f("kind"), read_status: f("read"), q: f("q"), tag: f("tag"), limit: 100, cursor: f("cursor") });
  const filtered = !!(f("kind") || f("read") || f("q") || f("tag"));
  return (
    <Page
      title="Library"
      meta="Things you saved. Richard does not open the links."
      actions={
        <button type="button" className="btn btn-primary" onClick={() => openCapture("link")}>
          Save a link or note
        </button>
      }
    >
      <div className="filters">
        <Select label="Kind" value={f("kind")} onChange={(kind) => set({ kind, cursor: null })} all="Everything" options={RESOURCE_KINDS.map((k): [string, string] => [k, resourceKindLabel(k)])} />
        <Segmented label="Read status" value={f("read")} onChange={(read) => set({ read, cursor: null })} options={[{ value: "", label: "All" }, { value: "unread", label: "Unread" }, { value: "reading", label: "Reading" }, { value: "read", label: "Read" }]} />
        <SearchBox label="Text" value={f("q")} onCommit={(v) => set({ q: v, cursor: null })} />
        <SearchBox label="Tag" value={f("tag")} onCommit={(tag) => set({ tag, cursor: null })} />
      </div>
      <Load q={q} empty={(d) => !d.items.length} emptyView={<Empty>{filtered ? "Nothing saved matches these filters." : "Nothing saved yet. Save papers, posts, repositories, books and ideas here."}</Empty>}>
        {(d) => (
          <>
            <ul className="ledger">
              {d.items.map((r) => (
                <Row key={r.id} r={r} />
              ))}
            </ul>
            {d.next_cursor && (
              <button type="button" className="btn" onClick={() => set({ cursor: d.next_cursor })}>
                Next page
              </button>
            )}
          </>
        )}
      </Load>
    </Page>
  );
}

function Row({ r }: { r: Resource }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();
  const update = async (body: Record<string, unknown>, done: string) => {
    const ok = await action.run(() => patch(`/resources/${r.id}`, body), done);
    if (ok) refreshPersonal();
    return !!ok;
  };
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const tags = String(data.get("tags"))
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
    const progress = String(data.get("progress") ?? "").trim();
    const body = { title: String(data.get("title")).trim(), annotations: String(data.get("annotations")).trim() || null, tags, ...(data.has("progress") ? { progress: progress ? Number(progress) / 100 : null } : {}) };
    if (await update(body, "Saved.")) setEditing(false);
  };
  return (
    <li className="entry">
      <p className="entry-meta">
        <span>{resourceKindLabel(r.kind)}</span>
        <time dateTime={r.saved_at}>saved {fmtDay(r.saved_at)}</time>
        {r.author && <span>{r.author}</span>}
        {r.read_at && <span>read {fmtDay(r.read_at)}</span>}
      </p>
      <h3>{r.url ? <External url={r.url}>{r.title}</External> : r.title}</h3>
      {r.annotations && <p className="entry-summary pre">{r.annotations}</p>}
      {r.progress !== null && <p className="small">{fmtPct(r.progress)} of the way through, as you recorded it.</p>}
      {r.read_history.length > 0 && (
        <details>
          <summary>Reading history ({r.read_history.length})</summary>
          <ul className="lines">
            {r.read_history.map((h) => (
              <li key={h.at}>
                <span className="mono small muted">{fmtDateTime(h.at)}</span> {words(h.status)}
              </li>
            ))}
          </ul>
        </details>
      )}
      <p className="chips">
        {r.tags.map((t) => (
          <span key={t}>{t}</span>
        ))}
        {r.auto_tags.map((t) => (
          <span key={`a-${t}`} className="auto" title="Tagged automatically">
            {t}
          </span>
        ))}
        {r.concepts.map((c) => (
          <Link key={c.slug} to={`/me/knowledge/${c.slug}`}>
            {c.name}
          </Link>
        ))}
        {r.development_id && <Link to={`/ai/d/${r.development_id}`}>In the AI feed</Link>}
        {r.conversation_id && <Link to={`/me/conversations/${r.conversation_id}`}>Conversation</Link>}
      </p>
      <div className="row">
        <Select label="Status" value={r.read_status} onChange={(v) => void update({ read_status: v }, `Marked ${words(v).toLowerCase()}.`)} options={[["unread", "Unread"], ["reading", "Reading"], ["read", "Read"]]} />
        <button type="button" className="btn btn-quiet" aria-expanded={editing} onClick={() => setEditing(!editing)}>
          {editing ? "Cancel" : "Annotate"}
        </button>
        <ConfirmButton label="Remove" confirm="Remove from library?" disabled={action.busy} onConfirm={() => void action.run(() => del(`/resources/${r.id}`), "Removed.").then(refreshPersonal)} />
      </div>
      {editing && (
        <form className="form" onSubmit={submit}>
          <Field label="Title" wide>
            <input name="title" required maxLength={300} defaultValue={r.title} />
          </Field>
          {(r.kind === "course" || r.kind === "book" || r.progress !== null) && (
            <Field label="Progress (%)">
              <input type="number" name="progress" min={0} max={100} defaultValue={r.progress === null ? "" : Math.round(r.progress * 100)} />
            </Field>
          )}
          <Field label="Your notes" wide>
            <textarea name="annotations" rows={3} defaultValue={r.annotations ?? ""} />
          </Field>
          <Field label="Tags (comma separated)" wide>
            <input name="tags" defaultValue={r.tags.join(", ")} />
          </Field>
          <FormError error={action.error} />
          <div className="form-actions">
            <button className="btn btn-primary" disabled={action.busy}>
              Save
            </button>
          </div>
        </form>
      )}
    </li>
  );
}
