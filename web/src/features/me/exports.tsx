// Full exports (decision D13): upload the file, pick conversations from an index with no
// message text, then review them in batches of up to 50 in the usual review screen.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, post, upload } from "../../lib/api";
import { fmtDateTime, fmtDay, fmtNum, plural } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, navigate, useFilters } from "../../lib/router";
import type { BatchPreview, ImportIndex, IndexedConversation } from "../../lib/types";
import { ConfirmButton, Empty, ErrorNote, FormError, Page, SearchBox, Section, Segmented, Skeleton, toast, useAction } from "../../ui/ui";
import { originLabel } from "./conversations";
import { setPreview } from "./forms";

const MAX_UPLOAD = 512 * 1024 * 1024;
const BATCH = 50;
export const DELETED_WHEN = "The uploaded file is deleted when you cancel, after 30 minutes unused, or once every conversation is done.";

export function UploadForm() {
  const action = useAction();
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const stop = useRef<AbortController | null>(null);
  useEffect(() => () => stop.current?.abort(), []);
  const tooBig = !!file && file.size > MAX_UPLOAD;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    const controller = new AbortController();
    stop.current = controller;
    setProgress(0);
    const index = await action.run(() => upload<ImportIndex>(`/imports/upload?name=${encodeURIComponent(file.name)}`, file, setProgress, controller.signal));
    setProgress(null);
    if (index) navigate(`/me/import?index=${index.index_id}`);
  };

  return (
    <form className="form" onSubmit={submit}>
      <label className="field field-wide">
        <span className="field-label">Export file (.zip or conversations.json, up to 512 MiB)</span>
        <input type="file" accept=".zip,.json,application/zip,application/json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <p className="small muted field-wide">Parsed on this machine. You choose which conversations to import and review each one before it is saved. {DELETED_WHEN}</p>
      {tooBig && <p className="field-error field-wide">That file is over 512 MiB.</p>}
      {progress !== null && (
        <div className="field-wide" role="status">
          <progress value={progress} max={1} aria-label="Upload progress" />
          <p className="small">{progress < 1 ? `Uploading ${Math.round(progress * 100)}%` : "Uploaded. Reading the file…"}</p>
        </div>
      )}
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={!file || tooBig || action.busy}>
          Upload and list conversations
        </button>
        {progress !== null && progress < 1 && (
          <button type="button" className="btn" onClick={() => stop.current?.abort()}>
            Stop upload
          </button>
        )}
      </div>
    </form>
  );
}

const statusText: Record<IndexedConversation["duplicate"]["status"], string> = { new: "New", duplicate: "Already imported", revision: "Changed since import" };

function Finished() {
  return (
    <Page title="Upload finished" narrow>
      <p className="observation">This upload is closed: every conversation was imported or skipped, it was cancelled, or it sat unused for 30 minutes. The file is deleted.</p>
      <div className="row">
        <Link to="/me/conversations" className="btn btn-primary">
          See your conversations
        </Link>
        <Link to="/me/import" className="btn">
          Upload another file
        </Link>
      </div>
    </Page>
  );
}

export function IndexView({ id }: { id: string }) {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const q = useApi<ImportIndex>(`/imports/index/${id}`, { q: f("q"), from: f("from"), to: f("to"), status: f("status"), limit: BATCH, cursor: f("cursor") });
  const [picked, setPicked] = useState<string[]>([]);
  const [skipDuplicates, setSkipDuplicates] = useState(true);
  const [closed, setClosed] = useState(false);
  const action = useAction();
  useEffect(() => {
    document.title = "Choose conversations · Richard";
  }, []);

  if (closed || q.error?.status === 404) return <Finished />;
  const index = q.data;
  if (!index)
    return (
      <Page title="Choose conversations">
        {q.error ? <ErrorNote error={q.error} onRetry={q.reload} /> : <Skeleton lines={8} />}
      </Page>
    );

  const pending = index.conversations.filter((c) => c.state === "pending");
  const allOnPage = pending.length > 0 && pending.every((c) => picked.includes(c.key));
  const toggle = (key: string, on: boolean) => setPicked((p) => (on ? [...p, key].slice(0, BATCH) : p.filter((k) => k !== key)));
  const filter = (patch: Record<string, string | null>) => set({ ...patch, cursor: null });

  const review = async (body: Record<string, unknown>) => {
    const batch = await action.run(async () => {
      try {
        return await post<BatchPreview>(`/imports/index/${id}/preview`, body);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) setClosed(true);
        throw error;
      }
    });
    if (!batch) return;
    if (!batch.conversations.length) return toast("Nothing matched: those conversations are already imported or skipped.");
    setPreview(batch);
    window.scrollTo(0, 0);
  };
  const cancel = async () => {
    const done = await action.run(() => post(`/imports/index/${id}/cancel`), "Upload deleted.");
    if (done !== undefined) navigate("/me/import");
  };

  return (
    <Page
      title="Choose conversations"
      meta={`${index.file_name}, ${originLabel[index.origin]}. ${plural(index.total, "conversation")}: ${fmtNum(index.new, 0)} new, ${fmtNum(index.duplicates, 0)} already imported, ${fmtNum(index.revisions, 0)} changed.`}
      actions={<ConfirmButton label="Cancel and delete the upload" confirm="Delete the uploaded file?" disabled={action.busy} onConfirm={() => void cancel()} />}
    >
      <p className="small muted">
        {DELETED_WHEN} Unused, it expires {fmtDateTime(index.expires_at)}.
      </p>
      {index.warnings.map((w) => (
        <p key={w} className="caveats">
          {w}
        </p>
      ))}
      <div className="filters">
        <SearchBox label="Title" value={f("q")} onCommit={(v) => filter({ q: v })} />
        <label className="field field-inline">
          <span className="field-label">Started from</span>
          <input type="date" value={f("from")} onChange={(e) => filter({ from: e.target.value })} />
        </label>
        <label className="field field-inline">
          <span className="field-label">Started to</span>
          <input type="date" value={f("to")} onChange={(e) => filter({ to: e.target.value })} />
        </label>
        <Segmented label="Status" value={f("status")} onChange={(v) => filter({ status: v })} options={[{ value: "", label: "All" }, { value: "new", label: "New" }, { value: "duplicate", label: "Imported" }, { value: "revision", label: "Changed" }]} />
      </div>

      <Section title="In the file" count={index.matched}>
        {index.conversations.length ? (
          <>
            {pending.length > 0 && (
              <label className="check">
                <input type="checkbox" checked={allOnPage} onChange={(e) => setPicked((p) => (e.target.checked ? [...new Set([...p, ...pending.map((c) => c.key)])].slice(0, BATCH) : p.filter((k) => !pending.some((c) => c.key === k))))} /> Select all on this page
              </label>
            )}
            <ul className="ledger">
              {index.conversations.map((c) => (
                <li key={c.key} className="entry pick">
                  <input type="checkbox" aria-label={`Select ${c.title}`} disabled={c.state !== "pending" || (!picked.includes(c.key) && picked.length >= BATCH)} checked={picked.includes(c.key)} onChange={(e) => toggle(c.key, e.target.checked)} />
                  <div>
                    <p className="entry-meta">
                      <span>{c.started_at ? fmtDay(c.started_at, true) : "date unknown"}</span>
                      <span>{plural(c.turn_count, "turn")}</span>
                      {c.model && <span>{c.model}</span>}
                      <span className={c.duplicate.status === "new" ? undefined : "warn"}>{statusText[c.duplicate.status]}</span>
                      {c.state !== "pending" && <span>{c.state === "imported" ? "Done: imported" : "Done: skipped"}</span>}
                      {c.duplicate.existing_id && <Link to={`/me/conversations/${c.duplicate.existing_id}`}>Open the saved one</Link>}
                    </p>
                    <p className="pick-title">{c.title}</p>
                  </div>
                </li>
              ))}
            </ul>
            <div className="row">
              {f("cursor") && (
                <button type="button" className="btn" onClick={() => set({ cursor: null })}>
                  First page
                </button>
              )}
              {index.next_cursor && (
                <button type="button" className="btn" onClick={() => set({ cursor: index.next_cursor })}>
                  Next page
                </button>
              )}
            </div>
          </>
        ) : (
          <Empty>No conversation matches these filters.</Empty>
        )}
      </Section>

      <FormError error={action.error} />
      <div className="confirm-bar">
        <span>
          {picked.length} selected (up to {BATCH} at a time)
        </span>
        {picked.length > 0 && (
          <button type="button" className="linkish" onClick={() => setPicked([])}>
            Clear
          </button>
        )}
        <span className="grow" />
        {picked.length === 0 && (
          <label className="check">
            <input type="checkbox" checked={skipDuplicates} onChange={(e) => setSkipDuplicates(e.target.checked)} /> Leave out already imported
          </label>
        )}
        {picked.length > 0 ? (
          <button type="button" className="btn btn-primary" disabled={action.busy} onClick={() => void review({ keys: picked, skip_duplicates: false })}>
            Review {picked.length} selected
          </button>
        ) : (
          <button type="button" className="btn btn-primary" disabled={action.busy} onClick={() => void review({ from: f("from") || null, to: f("to") || null, skip_duplicates: skipDuplicates })}>
            Review next {BATCH}
            {f("from") || f("to") ? " in these dates" : ""}
          </button>
        )}
      </div>
      {(f("q") || f("status")) && picked.length === 0 && <p className="small muted">“Review next {BATCH}” follows the dates only. To use the title or status filter, select conversations in the list.</p>}
    </Page>
  );
}
