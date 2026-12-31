// Imported conversations: your words and the AI's kept visibly apart, findings beside the turns they cite.
import { useMemo, useState, type FormEvent } from "react";
import { del, patch, post } from "../../lib/api";
import { fmtDay, plural } from "../../lib/format";
import { useDeclares } from "../../lib/openapi";
import { useApi } from "../../lib/query";
import { Link, navigate, useFilters } from "../../lib/router";
import type { ConversationDetail, ConversationSummary, Finding, FindingKind, Origin, Page as List, Project } from "../../lib/types";
import { ConfirmButton, Empty, Field, FormError, Load, Page, SearchBox, Section, Select, useAction } from "../../ui/ui";
import { ConceptNames, FINDING_KINDS, FindingItem, findingName } from "./findings";
import { refreshPersonal } from "./forms";

export const originLabel: Record<Origin, string> = { chatgpt: "ChatGPT", claude: "Claude", gemini: "Gemini", other: "Other AI", unknown: "Unknown AI" };
const ORIGINS = Object.entries(originLabel) as [Origin, string][];

export function ConversationRow({ c }: { c: ConversationSummary }) {
  const counts = Object.entries(c.finding_counts) as [FindingKind, number][];
  return (
    <li className="entry">
      <p className="entry-meta">
        <time dateTime={c.started_at ?? c.imported_at}>{fmtDay(c.started_at ?? c.imported_at)}</time>
        <span>{originLabel[c.origin]}</span>
        {c.model && <span>{c.model}</span>}
        <span>{plural(c.turn_count, "turn")}</span>
        {c.project && <Link to={`/me/projects/${c.project.id}`}>{c.project.name}</Link>}
      </p>
      <h3>
        <Link to={`/me/conversations/${c.id}`}>{c.title}</Link>
      </h3>
      {counts.length > 0 && (
        <p className="small muted">
          {counts
            .sort((a, b) => b[1] - a[1])
            .slice(0, 5)
            .map(([k, n]) => `${findingName(k)} ${n}`)
            .join(" · ")}
        </p>
      )}
      {c.concepts.length > 0 && (
        <p className="chips">
          {c.concepts.slice(0, 6).map((x) => (
            <Link key={x.slug} to={`/me/knowledge/${x.slug}`}>
              {x.name}
            </Link>
          ))}
        </p>
      )}
    </li>
  );
}

export function Conversations() {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const list = useApi<List<ConversationSummary>>("/conversations", { q: f("q"), origin: f("origin"), model: f("model"), subject: f("subject"), from: f("from"), to: f("to"), limit: 200 });
  const filtered = [...filters.keys()].length > 0;
  return (
    <Page
      title="Conversations"
      actions={
        <Link to="/me/import" className="btn btn-primary">
          Import conversations
        </Link>
      }
    >
      <div className="filters">
        <SearchBox label="Full text" value={f("q")} onCommit={(q) => set({ q })} />
        <Select label="AI" value={f("origin")} onChange={(origin) => set({ origin })} all="Any" options={ORIGINS} />
        <SearchBox label="Model" value={f("model")} onCommit={(model) => set({ model })} />
        <SearchBox label="Subject" value={f("subject")} onCommit={(subject) => set({ subject })} />
        <label className="field field-inline">
          <span className="field-label">From</span>
          <input type="date" value={f("from")} onChange={(e) => set({ from: e.target.value })} />
        </label>
        <label className="field field-inline">
          <span className="field-label">To</span>
          <input type="date" value={f("to")} onChange={(e) => set({ to: e.target.value })} />
        </label>
      </div>
      <Load q={list} empty={(d) => !d.items.length} emptyView={<Empty>{filtered ? "No conversation matches these filters." : "No conversations yet. Paste one or drop an export file on the Import page."}</Empty>}>
        {(d) => (
          <>
            <p className="small muted">{plural(d.total ?? d.items.length, "conversation")}</p>
            <ul className="ledger">
              {d.items.map((c) => (
                <ConversationRow key={c.id} c={c} />
              ))}
            </ul>
          </>
        )}
      </Load>
    </Page>
  );
}

export function Conversation({ id }: { id: string }) {
  const q = useApi<ConversationDetail>(`/conversations/${id}`);
  if (!q.data)
    return (
      <Page title="Conversation">
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  return <Detail c={q.data} />;
}

function Detail({ c }: { c: ConversationDetail }) {
  const [editing, setEditing] = useState(false);
  const [kind, setKind] = useState("");
  const [term, setTerm] = useState("");
  const action = useAction();
  const canAdd = useDeclares("/findings", "post");
  const projects = useApi<List<Project>>(editing ? "/projects" : null, { limit: 200 });
  const findings = useMemo(() => c.findings.filter((f) => !kind || f.kind === kind), [c.findings, kind]);
  // Each finding sits beside the first turn it cites.
  const beside = useMemo(() => {
    const map = new Map<number, Finding[]>();
    for (const f of findings) {
      const at = f.turn_idxs.length ? Math.min(...f.turn_idxs) : -1;
      map.set(at, [...(map.get(at) ?? []), f]);
    }
    return map;
  }, [findings]);
  const needle = term.trim().toLowerCase();
  const turns = c.turns.filter((t) => !needle || t.text.toLowerCase().includes(needle));
  const kinds = [...new Set(c.findings.map((f) => f.kind))];

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (k: string) => String(data.get(k) ?? "").trim() || null;
    const ok = await action.run(() => patch(`/conversations/${c.id}`, { title: text("title"), origin: data.get("origin"), model: text("model"), subject: text("subject"), project_id: text("project_id") }), "Conversation updated.");
    if (ok) {
      refreshPersonal();
      setEditing(false);
    }
  };
  const add = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const turn = Number(data.get("turn"));
    const ok = await action.run(
      () => post("/findings", { conversation_id: c.id, kind: data.get("kind"), text: String(data.get("text")).trim(), concept_slug: String(data.get("concept_slug")).trim() || null, turn_idxs: turn ? [turn - 1] : [] }),
      "Finding added.",
    );
    if (ok) {
      form.reset();
      refreshPersonal();
    }
  };

  return (
    <Page
      title={c.title}
      meta={[originLabel[c.origin], c.model, fmtDay(c.started_at ?? c.imported_at, true), plural(c.turn_count, "turn"), c.subject].filter(Boolean).join(" · ")}
      actions={
        <>
          <button
            type="button"
            className="btn"
            disabled={action.busy}
            onClick={() => void action.run(() => post("/resources", { kind: "conversation", title: c.title, conversation_id: c.id }), "Added to your library.").then(refreshPersonal)}
          >
            Add to library
          </button>
          <button type="button" className="btn" aria-expanded={editing} onClick={() => setEditing(!editing)}>
            {editing ? "Close" : "Edit details"}
          </button>
          <ConfirmButton
            label="Delete"
            confirm="Delete conversation and findings?"
            disabled={action.busy}
            onConfirm={() =>
              void action.run(() => del(`/conversations/${c.id}`), "Conversation deleted.").then(() => {
                refreshPersonal();
                navigate("/me/conversations");
              })
            }
          />
        </>
      }
    >
      <ConceptNames />
      {editing && (
        <form className="form" onSubmit={save}>
          <Field label="Title" wide>
            <input name="title" required maxLength={200} defaultValue={c.title} />
          </Field>
          <Field label="AI">
            <select name="origin" defaultValue={c.origin}>
              {ORIGINS.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Model">
            <input name="model" defaultValue={c.model ?? ""} maxLength={100} />
          </Field>
          <Field label="Subject">
            <input name="subject" defaultValue={c.subject ?? ""} />
          </Field>
          <Field label="Project">
            <select name="project_id" key={projects.data ? "ready" : "loading"} defaultValue={c.project?.id ?? ""}>
              <option value="">None</option>
              {projects.data?.items.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </Field>
          <FormError error={action.error} />
          <div className="form-actions">
            <button className="btn btn-primary" disabled={action.busy}>
              Save
            </button>
          </div>
        </form>
      )}
      {c.revisions.length > 0 && (
        <p className="small muted">
          Revisions:{" "}
          {c.revisions.map((r) => (
            <Link key={r.id} to={`/me/conversations/${r.id}`}>
              imported {fmtDay(r.imported_at)}{" "}
            </Link>
          ))}
        </p>
      )}
      <div className="filters">
        <label className="field field-inline">
          <span className="field-label">Find in this conversation</span>
          <input type="search" value={term} onChange={(e) => setTerm(e.target.value)} />
        </label>
        <Select label="Findings" value={kind} onChange={setKind} all={`All ${c.findings.length}`} options={kinds.map((k): [string, string] => [k, findingName(k)])} />
      </div>
      {turns.length === 0 && <Empty>No turn contains that text.</Empty>}
      <ol className="turns">
        {turns.map((t) => (
          <li key={t.idx} className={`turn turn-${t.role}`}>
            <div className="turn-body">
              <p className="turn-role">
                {t.role === "user" ? "You" : t.role === "assistant" ? originLabel[c.origin] : "Unknown speaker"} <span className="mono muted">{t.idx + 1}</span>
              </p>
              <p className="pre">{t.text}</p>
            </div>
            {beside.get(t.idx) && (
              <ul className="margin" aria-label={`Findings for turn ${t.idx + 1}`}>
                {beside.get(t.idx)!.map((f) => (
                  <FindingItem key={f.id} f={f} />
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
      {beside.get(-1) && (
        <Section title="Findings about the whole conversation">
          <ul className="ledger">
            {beside.get(-1)!.map((f) => (
              <FindingItem key={f.id} f={f} />
            ))}
          </ul>
        </Section>
      )}
      {c.findings.length === 0 && <Empty>No findings were recorded for this conversation.</Empty>}
      {canAdd && (
        <Section title="Add a finding">
          <form className="form" onSubmit={add}>
            <Field label="Kind">
              <select name="kind">
                {FINDING_KINDS.map((k) => (
                  <option key={k} value={k}>
                    {findingName(k)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Turn number (optional)">
              <input type="number" name="turn" min={1} max={c.turns.length} />
            </Field>
            <Field label="Concept (optional)">
              <input name="concept_slug" list="concept-slugs" />
            </Field>
            <Field label="Text" wide>
              <textarea name="text" rows={2} required maxLength={1000} />
            </Field>
            <FormError error={action.error} />
            <div className="form-actions">
              <button className="btn btn-primary" disabled={action.busy}>
                Add finding
              </button>
            </div>
          </form>
        </Section>
      )}
      <p className="small muted">Editing or rejecting a finding updates your knowledge and AI-use estimates. The turns themselves are never changed.</p>
    </Page>
  );
}
