import { cloneElement, isValidElement, useCallback, useEffect, useId, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { ExternalLink as ExternalIcon, X } from "lucide-react";
import { ApiError, errorText } from "../lib/api";
import { fmtDateTime, fmtNum, safeExternal } from "../lib/format";
import type { Query } from "../lib/query";
import { Link } from "../lib/router";
import type { EvidenceClass, Level } from "../lib/types";

const narrowQuery = () => window.matchMedia("(max-width: 45rem)");
/** True at phone width, the same breakpoint as the stylesheet. */
export const useNarrow = () =>
  useSyncExternalStore(
    (f) => {
      const query = narrowQuery();
      query.addEventListener("change", f);
      return () => query.removeEventListener("change", f);
    },
    () => narrowQuery().matches,
  );

/* ---------- page structure ---------- */

export function Page({ title, meta, actions, children, narrow }: { title: ReactNode; meta?: ReactNode; actions?: ReactNode; children: ReactNode; narrow?: boolean }) {
  useEffect(() => {
    if (typeof title === "string") document.title = `${title} · Richard`;
  }, [title]);
  return (
    <div className={narrow ? "page page-narrow" : "page"}>
      <header className="page-head">
        <div>
          <h1>{title}</h1>
          {meta && <p className="page-meta">{meta}</p>}
        </div>
        {actions && <div className="page-actions">{actions}</div>}
      </header>
      {children}
    </div>
  );
}

export function Section({ title, id, more, count, actions, children }: { title: string; id?: string; more?: { to: string; label: string }; count?: number; actions?: ReactNode; children: ReactNode }) {
  const heading = useId();
  return (
    <section className="section" id={id} aria-labelledby={heading}>
      <header className="section-head">
        <h2 id={heading}>
          {title}
          {count !== undefined && <span className="count"> {fmtNum(count, 0)}</span>}
        </h2>
        {actions}
        {more && (
          <Link to={more.to} className="more">
            {more.label}
          </Link>
        )}
      </header>
      {children}
    </section>
  );
}

/* ---------- truthful states ---------- */

export function Skeleton({ lines = 4 }: { lines?: number }) {
  return (
    <div className="skeleton" role="status" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} style={{ width: `${[92, 64, 80, 48, 72][i % 5]}%` }} />
      ))}
    </div>
  );
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <p>{children}</p>
      {action}
    </div>
  );
}

export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const api = error instanceof ApiError ? error : null;
  return (
    <div className="error-note" role="alert">
      <p>
        <strong>{api?.code === "offline" ? "Offline." : api?.code === "not_found" ? "Not found." : "That did not work."}</strong> {errorText(error)}
      </p>
      {api?.requestId && <p className="mono small">Request ID {api.requestId}</p>}
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

/** Loading, error, stale and empty states around one query. */
export function Load<T>({ q, lines, empty, emptyView, children }: { q: Query<T>; lines?: number; empty?: (data: T) => boolean; emptyView?: ReactNode; children: (data: T) => ReactNode }) {
  if (q.data === undefined) {
    if (q.error) return <ErrorNote error={q.error} onRetry={q.reload} />;
    return <Skeleton lines={lines} />;
  }
  return (
    <>
      {q.stale && (
        <div className="stale" role="status">
          Showing data loaded {fmtDateTime(new Date(q.updatedAt).toISOString())}. The last update failed: {errorText(q.error)}{" "}
          <button type="button" className="linkish" onClick={q.reload}>
            Retry
          </button>
        </div>
      )}
      {empty?.(q.data) ? emptyView : children(q.data)}
    </>
  );
}

/* ---------- values ---------- */

export function Unknown() {
  return (
    <span className="unknown">
      <span aria-hidden="true">—</span>
      <span className="sr-only">unknown</span>
    </span>
  );
}
export function show<T>(value: T | null | undefined, format: (v: T) => ReactNode = (v) => String(v)): ReactNode {
  return value === null || value === undefined || value === "" ? <Unknown /> : format(value);
}

export const evidenceLabel: Record<EvidenceClass, string> = {
  independent_test: "Independently tested",
  author_report: "Reported by author",
  demo_only: "Demo only",
  disputed: "Disputed",
  unverified: "Unverified",
  rumour: "Rumour or leak",
};
export function Evidence({ value, label }: { value: string; label?: string }) {
  return <span className={`evidence ev-${value}`}>{label || (evidenceLabel[value as EvidenceClass] ?? value)}</span>;
}

/** Global and personal importance, as two worded levels. No score badges. */
export function Levels({ global, personal }: { global: Level; personal: Level }) {
  return (
    <span className="levels">
      <span data-level={global}>Industry: {global}</span>
      <span data-level={personal}>You: {personal}</span>
    </span>
  );
}

export function External({ url, children, className }: { url: string | null | undefined; children: ReactNode; className?: string }) {
  const safe = safeExternal(url);
  if (!safe) return <span className={className}>{children}</span>;
  return (
    <a href={safe} target="_blank" rel="noreferrer noopener" className={`external ${className ?? ""}`}>
      {children}
      <ExternalIcon size={12} aria-hidden="true" />
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

/** Wide content scrolls inside a labelled, focusable region; the page never scrolls sideways. */
export function Scroller({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="scroller" role="region" aria-label={label} tabIndex={0}>
      {children}
    </div>
  );
}

/** A number that counts to its new value when a refresh changes it. */
export function Tick({ value }: { value: number }) {
  const [shown, setShown] = useState(value);
  const [changed, setChanged] = useState(false);
  const previous = useRef(value);
  useEffect(() => {
    const from = previous.current;
    previous.current = value;
    if (from === value) return;
    setChanged(true);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setShown(value);
      return;
    }
    const start = performance.now();
    let frame = requestAnimationFrame(function step(time) {
      const t = Math.min(1, (time - start) / 450);
      setShown(Math.round(from + (value - from) * t));
      if (t < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return <span className={changed ? "tick changed" : "tick"}>{fmtNum(shown, 0)}</span>;
}

/* ---------- controls ---------- */

export function Segmented<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, hint, error, children, wide }: { label: string; hint?: string; error?: string; children: ReactNode; wide?: boolean }) {
  const help = useId();
  const described = hint || error;
  // The hint describes the control; only the label text names it.
  return (
    <div className={wide ? "field field-wide" : "field"}>
      <label className="field">
        <span className="field-label">{label}</span>
        {described && isValidElement<{ "aria-describedby"?: string }>(children) ? cloneElement(children, { "aria-describedby": help }) : children}
      </label>
      {described && (
        <small id={help} className={error ? "field-error" : undefined} role={error ? "alert" : undefined}>
          {error ?? hint}
        </small>
      )}
    </div>
  );
}

export function Select({ label, value, onChange, options, all }: { label: string; value: string; onChange: (v: string) => void; options: (string | [string, string])[]; all?: string }) {
  return (
    <label className="field field-inline">
      <span className="field-label">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {all !== undefined && <option value="">{all}</option>}
        {options.map((o) => {
          const [v, text] = typeof o === "string" ? [o, o] : o;
          return (
            <option key={v} value={v}>
              {text}
            </option>
          );
        })}
      </select>
    </label>
  );
}

/** Text filter that commits on Enter or blur, so typing does not refetch per key. */
export function SearchBox({ label, value, onCommit, placeholder }: { label: string; value: string; onCommit: (v: string) => void; placeholder?: string }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  return (
    <form
      className="field field-inline"
      role="search"
      onSubmit={(e) => {
        e.preventDefault();
        onCommit(draft.trim());
      }}
    >
      <label className="field-label" htmlFor={`q-${label}`}>
        {label}
      </label>
      <input id={`q-${label}`} type="search" value={draft} placeholder={placeholder} onChange={(e) => setDraft(e.target.value)} onBlur={() => draft.trim() !== value && onCommit(draft.trim())} />
    </form>
  );
}

export function Dialog({ open, onClose, title, children, side }: { open: boolean; onClose: () => void; title: string; children: ReactNode; side?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      // React's autoFocus runs before the dialog is shown, so place focus on the first field here.
      dialog.querySelector<HTMLElement>(".dialog-head ~ * :is(input:not([type=hidden]), textarea, select)")?.focus();
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className={side ? "sheet" : "modal"}
      aria-labelledby={heading}
      // Escape: update state at once. The later "close" event can race a quick reopen.
      onCancel={(e) => {
        if (e.target !== ref.current) return; // a file picker inside also fires "cancel"
        e.preventDefault();
        onClose();
      }}
      onClose={() => open && !ref.current?.open && onClose()}
      onClick={(e) => e.target === ref.current && onClose()}
    >
      {open && (
        <div className="dialog-body">
          <header className="dialog-head">
            <h2 id={heading}>{title}</h2>
            <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>
              <X size={18} aria-hidden="true" />
            </button>
          </header>
          {children}
        </div>
      )}
    </dialog>
  );
}

/** Two-step button for destructive row actions. */
export function ConfirmButton({ label, confirm, onConfirm, disabled }: { label: string; confirm: string; onConfirm: () => void; disabled?: boolean }) {
  const [armed, setArmed] = useState(false);
  return (
    <button
      type="button"
      className={armed ? "btn btn-danger" : "btn btn-quiet"}
      disabled={disabled}
      onBlur={() => setArmed(false)}
      onClick={() => {
        if (armed) onConfirm();
        setArmed(!armed);
      }}
    >
      {armed ? confirm : label}
    </button>
  );
}

/* ---------- actions and toasts ---------- */

type Toast = { id: number; text: string; error?: boolean; undo?: () => void };
let toasts: Toast[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((f) => f());

export function toast(text: string, options: { error?: boolean; undo?: () => void } = {}) {
  const id = nextId++;
  toasts = [...toasts.slice(-2), { id, text, ...options }];
  emit();
  setTimeout(() => dismiss(id), options.error || options.undo ? 9000 : 4000);
}
function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

export function Toaster() {
  const list = useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => listeners.delete(f);
    },
    () => toasts,
  );
  return (
    <div className="toaster" aria-live="polite">
      {list.map((t) => (
        <div key={t.id} className={t.error ? "toast toast-error" : "toast"}>
          <span>{t.text}</span>
          {t.undo && (
            <button
              type="button"
              className="linkish"
              onClick={() => {
                t.undo?.();
                dismiss(t.id);
              }}
            >
              Undo
            </button>
          )}
          <button type="button" className="icon-btn" aria-label="Dismiss message" onClick={() => dismiss(t.id)}>
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
}

/** Run one side effect at a time, keeping its error for the form that started it. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const running = useRef(false);
  const run = useCallback(async <T,>(work: () => Promise<T>, done?: string): Promise<T | undefined> => {
    if (running.current) return undefined; // no double submits
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      const result = await work();
      if (done) toast(done);
      return result;
    } catch (e) {
      const apiError = e instanceof ApiError ? e : new ApiError(0, "error", errorText(e), null, false, null);
      setError(apiError);
      toast(apiError.message, { error: true });
      return undefined;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }, []);
  return { run, busy, error };
}

export function FormError({ error }: { error: ApiError | null }) {
  if (!error) return null;
  return (
    <div className="error-note" role="alert">
      <p>{error.message}</p>
      {error.fields && (
        <ul>
          {Object.entries(error.fields).map(([k, v]) => (
            <li key={k}>
              {k}: {v}
            </li>
          ))}
        </ul>
      )}
      {error.requestId && <p className="mono small">Request ID {error.requestId}</p>}
    </div>
  );
}
