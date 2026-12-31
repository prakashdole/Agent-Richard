// The five capture forms. The capture sheet and the Me views share them.
import { useState, useSyncExternalStore, type FormEvent } from "react";
import { patch, post } from "../../lib/api";
import { dayOf, isInstagram, today, words } from "../../lib/format";
import { invalidate, useApi } from "../../lib/query";
import type { Activity, ActivityKind, BatchPreview, ConceptSummary, Experiment, ImportPreview, Origin, Page, Project, Resource } from "../../lib/types";
import { Field, FormError, useAction } from "../../ui/ui";

export const ACTIVITY_KINDS: ActivityKind[] = ["worked", "researched", "studied", "built", "experimented", "problem", "solved", "decision", "concept", "unfinished"];
export const RESOURCE_KINDS = ["paper", "tweet", "reddit", "repo", "article", "video", "course", "book", "note", "conversation", "idea", "bookmark"];

export const resourceKindLabel = (k: string) => (k === "tweet" ? "Post on X" : k === "reddit" ? "Reddit post" : k === "repo" ? "Repository" : words(k));

const num = (v: FormDataEntryValue | null) => (v === null || String(v).trim() === "" ? null : Number(v));
const str = (v: FormDataEntryValue | null) => String(v ?? "").trim() || null;
const list = (v: FormDataEntryValue | null) =>
  String(v ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

/** After any personal write, the views that derive from it are out of date. */
export const refreshPersonal = () => invalidate("/home", "/activit", "/analytics", "/knowledge", "/projects", "/experiments", "/resources", "/conversations", "/findings", "/dependency", "/connect", "/briefing", "/search");

function ProjectSelect({ name, value }: { name: string; value?: string | null }) {
  const projects = useApi<Page<Project>>("/projects", { limit: 200 });
  return (
    <Field label="Project">
      {/* Re-mount once options arrive so the default sticks. */}
      <select name={name} key={projects.data ? "ready" : "loading"} defaultValue={value ?? ""}>
        <option value="">None</option>
        {projects.data?.items.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
    </Field>
  );
}

export function ActivityForm({ initial, onDone }: { initial?: Activity; onDone?: () => void }) {
  const action = useAction();
  const [kind, setKind] = useState<ActivityKind>(initial?.kind ?? "worked");
  const [conceptError, setConceptError] = useState<string>();
  const concepts = useApi<Page<ConceptSummary>>("/knowledge/concepts", { limit: 500 });

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const names = list(data.get("concepts"));
    const slugs: string[] = [];
    for (const name of names) {
      const lower = name.toLowerCase();
      const found = concepts.data?.items.find((c) => c.name.toLowerCase() === lower || c.slug === lower.replace(/\s+/g, "-"));
      slugs.push(found?.slug ?? lower.replace(/\s+/g, "-"));
      if (!found && concepts.data && concepts.data.next_cursor === null) return setConceptError(`No concept called "${name}".`);
    }
    setConceptError(undefined);
    const body = {
      kind,
      title: str(data.get("title")),
      details: str(data.get("details")),
      day: str(data.get("day")),
      minutes: num(data.get("minutes")),
      project_id: str(data.get("project_id")),
      ai_assisted: data.get("ai_assisted"),
      state: kind === "problem" || kind === "unfinished" ? (data.get("state") ?? "open") : null,
      ...(names.length || initial ? { concepts: slugs } : {}),
    };
    const saved = await action.run(() => (initial ? patch<Activity>(`/activities/${initial.id}`, body) : post<Activity>("/activities", body)), initial ? "Activity updated." : "Activity logged.");
    if (saved) {
      form.reset();
      refreshPersonal();
      onDone?.();
    }
  };

  return (
    <form className="form" onSubmit={submit}>
      <Field label="What did you do?" wide>
        <input name="title" required maxLength={200} defaultValue={initial?.title} autoFocus placeholder="Benchmarked vLLM with a draft model" />
      </Field>
      <Field label="Kind">
        <select name="kind" value={kind} onChange={(e) => setKind(e.target.value as ActivityKind)}>
          {ACTIVITY_KINDS.map((k) => (
            <option key={k} value={k}>
              {words(k)}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Day">
        <input type="date" name="day" defaultValue={initial?.day ?? today()} max={today()} />
      </Field>
      <Field label="Minutes (optional)">
        <input type="number" name="minutes" min={0} max={1440} inputMode="numeric" defaultValue={initial?.minutes ?? ""} />
      </Field>
      <ProjectSelect name="project_id" value={initial?.project?.id} />
      <Field label="AI help">
        <select name="ai_assisted" defaultValue={initial?.ai_assisted ?? "unknown"}>
          <option value="unknown">Not saying</option>
          <option value="none">None</option>
          <option value="some">Some</option>
          <option value="most">Most of it</option>
        </select>
      </Field>
      {(kind === "problem" || kind === "unfinished") && (
        <Field label="State">
          <select name="state" defaultValue={initial?.state ?? "open"}>
            <option value="open">Open</option>
            <option value="done">Done</option>
          </select>
        </Field>
      )}
      <Field label="Concepts (optional, comma separated)" error={conceptError} wide>
        <input name="concepts" list="concept-names" defaultValue={initial?.concepts.map((c) => c.name).join(", ")} />
      </Field>
      <datalist id="concept-names">
        {concepts.data?.items.map((c) => <option key={c.slug} value={c.name} />)}
      </datalist>
      <Field label="Details (optional)" wide>
        <textarea name="details" rows={3} maxLength={5000} defaultValue={initial?.details ?? ""} />
      </Field>
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={action.busy}>
          {initial ? "Save changes" : "Log activity"}
        </button>
      </div>
    </form>
  );
}

/* ---------- conversation import ---------- */

// The preview holds private text, so it lives in memory only and is gone on reload.
let preview: ImportPreview | BatchPreview | null = null;
const previewListeners = new Set<() => void>();
export function setPreview(next: ImportPreview | BatchPreview | null) {
  preview = next;
  previewListeners.forEach((f) => f());
}
export const usePreview = () =>
  useSyncExternalStore(
    (f) => {
      previewListeners.add(f);
      return () => previewListeners.delete(f);
    },
    () => preview,
  );

const MAX_BYTES = 5 * 1024 * 1024;
/** The separator the parser splits on; each text box is sent as its own conversation. */
const SPLIT = "\n\n--- new conversation ---\n\n";

async function readFile(file: File) {
  if (/\.(zip|gz)$/i.test(file.name)) {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return { name: file.name, content: btoa(binary), encoding: "base64" as const };
  }
  return { name: file.name, content: await file.text(), encoding: "text" as const };
}

export function ImportForm({ onPreview }: { onPreview: () => void }) {
  const action = useAction();
  const [texts, setTexts] = useState([""]);
  const [files, setFiles] = useState<File[]>([]);
  const [origin, setOrigin] = useState<Origin | "">("");
  const [model, setModel] = useState("");
  const [over, setOver] = useState(false);
  const text = texts.filter((t) => t.trim()).join(SPLIT);
  const size = files.reduce((n, f) => n + f.size, new Blob([text]).size);
  const tooBig = size > MAX_BYTES;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await action.run(async () =>
      post<ImportPreview>("/imports/preview", {
        ...(text ? { text } : {}),
        ...(files.length ? { files: await Promise.all(files.map(readFile)) } : {}),
        ...(origin ? { origin } : {}),
        ...(model.trim() ? { model: model.trim() } : {}),
      }),
    );
    if (result) {
      setPreview(result);
      setTexts([""]);
      setFiles([]);
      onPreview();
    }
  };

  return (
    <form
      className="form"
      onSubmit={submit}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        setFiles((f) => [...f, ...Array.from(e.dataTransfer.files)]);
      }}
    >
      {texts.map((value, i) => (
        <div className="field-wide" key={i}>
          <Field label={i === 0 ? "Paste a conversation" : `Conversation ${i + 1}`} hint={i === 0 ? "Stays on this machine. You review every turn, redaction and finding before anything is saved." : undefined}>
            <textarea
              rows={i === 0 ? 8 : 5}
              value={value}
              onChange={(e) => setTexts(texts.map((t, n) => (n === i ? e.target.value : t)))}
              autoFocus={i === texts.length - 1}
              placeholder={"You: why is my acceptance rate low?\nAssistant: …"}
            />
          </Field>
          {i > 0 && (
            <button type="button" className="linkish" onClick={() => setTexts(texts.filter((_, n) => n !== i))}>
              Remove conversation {i + 1}
            </button>
          )}
        </div>
      ))}
      <div className="field-wide">
        <button type="button" className="btn" onClick={() => setTexts([...texts, ""])}>
          Add another conversation
        </button>
        <p className="small muted">One box holds one conversation. Inside a single paste, a line of ===== or a “# Title” line before your next message also starts a new one. A plain --- does not.</p>
      </div>
      <div className={over ? "drop over field-wide" : "drop field-wide"}>
        <label className="field">
          <span className="field-label">Or drop export files here (JSON, Markdown, text or ZIP)</span>
          <input type="file" multiple accept=".json,.jsonl,.md,.markdown,.txt,.html,.zip" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
          <small>Up to 5 MiB here. A whole account export goes under “Full export” on the Import page.</small>
        </label>
        {files.length > 0 && (
          <ul className="small">
            {files.map((f, i) => (
              <li key={`${f.name}-${i}`}>
                {f.name}{" "}
                <button type="button" className="linkish" onClick={() => setFiles(files.filter((_, n) => n !== i))}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Field label="Which AI">
        <select value={origin} onChange={(e) => setOrigin(e.target.value as Origin | "")}>
          <option value="">Work it out</option>
          <option value="chatgpt">ChatGPT</option>
          <option value="claude">Claude</option>
          <option value="gemini">Gemini</option>
          <option value="other">Other</option>
        </select>
      </Field>
      <Field label="Model (optional)">
        <input value={model} onChange={(e) => setModel(e.target.value)} maxLength={100} />
      </Field>
      {tooBig && (
        <p className="field-error field-wide">
          That is more than 5 MiB. Upload a whole export under “Full export” on the Import page, or paste smaller parts.
        </p>
      )}
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={action.busy || tooBig || (!text && !files.length)}>
          {action.busy ? "Reading…" : "Preview"}
        </button>
      </div>
    </form>
  );
}

/* ---------- experiment ---------- */

type NumberField = [keyof Experiment, string];
const PERF: NumberField[] = [["prefill_tps", "Prefill tokens/s"], ["decode_tps", "Decode tokens/s"], ["memory_used_gb", "Memory used (GB)"]];
const SETUP: NumberField[] = [["gpu_count", "GPU count"], ["gpu_memory_gb", "GPU memory (GB)"], ["context_length", "Context length"], ["concurrency", "Concurrent users"]];

export function ExperimentForm({ initial, full, onDone }: { initial?: Experiment; full?: boolean; onDone?: (e: Experiment) => void }) {
  const action = useAction();
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const body: Record<string, unknown> = { title: str(data.get("title")), status: data.get("status"), project_id: str(data.get("project_id")) };
    for (const key of ["model_name", "model_version", "gpu", "engine", "engine_version", "quantisation", "failure_reason", "config_text", "results_text", "notes"]) body[key] = str(data.get(key));
    for (const [key] of [...PERF, ...SETUP]) body[key] = num(data.get(key));
    for (const key of ["aggregate_tps", "ttft_ms", "hourly_cost_usd"]) body[key] = num(data.get(key));
    const runAt = str(data.get("run_at"));
    body.run_at = runAt ? `${runAt}T12:00:00Z` : null;
    const spec = {
      method: str(data.get("spec_method")),
      draft_model: str(data.get("spec_draft")),
      num_speculative_tokens: num(data.get("spec_tokens")),
      acceptance_rate: num(data.get("spec_rate")) === null ? null : (num(data.get("spec_rate")) as number) / 100,
    };
    body.spec_decoding = Object.values(spec).some((v) => v !== null) ? spec : null;
    const saved = await action.run(() => (initial ? patch<Experiment>(`/experiments/${initial.id}`, body) : post<Experiment>("/experiments", body)), initial ? "Experiment updated." : "Experiment saved.");
    if (saved) {
      form.reset();
      refreshPersonal();
      onDone?.(saved);
    }
  };
  const value = (key: keyof Experiment) => (initial?.[key] ?? "") as string | number;
  const number = ([key, label]: NumberField) => (
    <Field key={key} label={label}>
      <input type="number" name={key} min={0} step="any" inputMode="decimal" defaultValue={value(key)} />
    </Field>
  );
  const text = (key: keyof Experiment, label: string, placeholder?: string) => (
    <Field label={label}>
      <input name={key} defaultValue={value(key)} placeholder={placeholder} maxLength={200} />
    </Field>
  );

  return (
    <form className="form" onSubmit={submit}>
      <Field label="Title" wide>
        <input name="title" required maxLength={200} defaultValue={initial?.title} autoFocus placeholder="Qwen 3 32B on one L40S, EAGLE draft" />
      </Field>
      <Field label="Outcome">
        <select name="status" defaultValue={initial?.status ?? "success"}>
          <option value="success">Success</option>
          <option value="partial">Partial</option>
          <option value="failed">Failed</option>
        </select>
      </Field>
      {text("model_name", "Model")}
      {text("gpu", "GPU")}
      {text("engine", "Inference engine")}
      {number(["aggregate_tps", "Aggregate tokens/s"])}
      {number(["ttft_ms", "Time to first token (ms)"])}
      {number(["hourly_cost_usd", "Hourly cost (USD)"])}
      <details className="field-wide" open={full}>
        <summary>More fields: versions, setup, speculative decoding, files</summary>
        <div className="form">
          {text("model_version", "Model version")}
          {text("engine_version", "Engine version")}
          {text("quantisation", "Quantisation")}
          {SETUP.map(number)}
          {PERF.map(number)}
          <Field label="Run on">
            <input type="date" name="run_at" defaultValue={initial?.run_at ? dayOf(initial.run_at) : today()} />
          </Field>
          <ProjectSelect name="project_id" value={initial?.project?.id} />
          <Field label="Speculative method">
            <input name="spec_method" defaultValue={initial?.spec_decoding?.method ?? ""} />
          </Field>
          <Field label="Draft model">
            <input name="spec_draft" defaultValue={initial?.spec_decoding?.draft_model ?? ""} />
          </Field>
          <Field label="Speculative tokens">
            <input type="number" name="spec_tokens" min={0} defaultValue={initial?.spec_decoding?.num_speculative_tokens ?? ""} />
          </Field>
          <Field label="Acceptance rate (%)">
            <input type="number" name="spec_rate" min={0} max={100} step="any" defaultValue={initial?.spec_decoding?.acceptance_rate == null ? "" : initial.spec_decoding.acceptance_rate * 100} />
          </Field>
          <Field label="Failure reason" wide>
            <input name="failure_reason" defaultValue={initial?.failure_reason ?? ""} />
          </Field>
          <Field label="Configuration file" wide>
            <textarea className="mono" name="config_text" rows={4} defaultValue={initial?.config_text ?? ""} />
          </Field>
          <Field label="Results" wide>
            <textarea name="results_text" rows={3} defaultValue={initial?.results_text ?? ""} />
          </Field>
          <Field label="Notes" wide>
            <textarea name="notes" rows={2} defaultValue={initial?.notes ?? ""} />
          </Field>
        </div>
      </details>
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={action.busy}>
          {initial ? "Save changes" : "Save experiment"}
        </button>
      </div>
    </form>
  );
}

/* ---------- link or resource ---------- */

export function LinkForm({ onDone }: { onDone?: () => void }) {
  const action = useAction();
  const [urlError, setUrlError] = useState<string>();
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const url = str(data.get("url"));
    if (url && isInstagram(url)) return setUrlError("Instagram links are not accepted.");
    setUrlError(undefined);
    const title = str(data.get("title"));
    const annotations = str(data.get("annotations"));
    const track = data.get("track") === "on";
    const saved = await action.run(async () => {
      const resource = await post<Resource>("/resources", { kind: data.get("kind"), url, title, annotations, tags: list(data.get("tags")) });
      if (track && url) await post("/intel/manual", { url, title, note: annotations });
      return resource;
    }, "Saved to your library.");
    if (saved) {
      form.reset();
      refreshPersonal();
      if (track) invalidate("/intel");
      onDone?.();
    }
  };
  return (
    <form className="form" onSubmit={submit}>
      <Field label="Link (leave empty for a note or an idea)" error={urlError} wide>
        <input name="url" type="url" inputMode="url" placeholder="https://" autoFocus />
      </Field>
      <Field label="Kind">
        <select name="kind" defaultValue="article">
          {RESOURCE_KINDS.map((k) => (
            <option key={k} value={k}>
              {resourceKindLabel(k)}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Title">
        <input name="title" maxLength={300} />
      </Field>
      <Field label="Your note" wide>
        <textarea name="annotations" rows={3} />
      </Field>
      <Field label="Tags (comma separated)" wide>
        <input name="tags" />
      </Field>
      <label className="check field-wide">
        <input type="checkbox" name="track" /> Also add it to the AI feed
      </label>
      <p className="small muted field-wide">Richard does not open the link. It stores what you type.</p>
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={action.busy}>
          Save
        </button>
      </div>
    </form>
  );
}

/* ---------- project ---------- */

export function ProjectForm({ initial, onDone }: { initial?: Project; onDone?: (p: Project) => void }) {
  const action = useAction();
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const body = {
      name: str(data.get("name")),
      status: data.get("status"),
      stage: str(data.get("stage")),
      description: str(data.get("description")),
      technologies: list(data.get("technologies")),
      repos: list(data.get("repos")).map((r) => r.replace(/^https?:\/\/github\.com\//i, "").replace(/\/$/, "")),
    };
    const saved = await action.run(() => (initial ? patch<Project>(`/projects/${initial.id}`, body) : post<Project>("/projects", body)), initial ? "Project updated." : "Project added.");
    if (saved) {
      form.reset();
      refreshPersonal();
      onDone?.(saved);
    }
  };
  return (
    <form className="form" onSubmit={submit}>
      <Field label="Name" wide>
        <input name="name" required maxLength={120} defaultValue={initial?.name} autoFocus />
      </Field>
      <Field label="Status">
        <select name="status" defaultValue={initial?.status ?? "active"}>
          <option value="active">Active</option>
          <option value="idea">Idea</option>
          <option value="completed">Completed</option>
          <option value="abandoned">Abandoned</option>
        </select>
      </Field>
      <Field label="Current stage">
        <input name="stage" maxLength={120} defaultValue={initial?.stage ?? ""} placeholder="Prototype" />
      </Field>
      <Field label="What is it?" wide>
        <textarea name="description" rows={3} defaultValue={initial?.description ?? ""} />
      </Field>
      <Field label="Technologies (comma separated)" wide>
        <input name="technologies" defaultValue={initial?.technologies.join(", ")} placeholder="vLLM, CUDA, FastAPI" />
      </Field>
      <Field label="GitHub repositories (owner/name, comma separated)" wide>
        <input name="repos" defaultValue={initial?.repos.join(", ")} />
      </Field>
      <FormError error={action.error} />
      <div className="form-actions">
        <button className="btn btn-primary" disabled={action.busy}>
          {initial ? "Save changes" : "Add project"}
        </button>
      </div>
    </form>
  );
}
