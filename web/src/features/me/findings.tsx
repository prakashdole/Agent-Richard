// Automatic findings are estimates: each one can be edited, rejected or restored.
import { useState, type FormEvent } from "react";
import { patch } from "../../lib/api";
import { words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link } from "../../lib/router";
import type { ConceptSummary, Finding, FindingKind, Page } from "../../lib/types";
import { Field, FormError, useAction } from "../../ui/ui";
import { refreshPersonal } from "./forms";

export const FINDING_KINDS: FindingKind[] = [
  "topic", "question", "concept_mention", "new_concept", "familiar_concept", "struggle", "repeated_question", "misunderstanding",
  "research", "decision", "project", "idea", "unanswered_question", "delegated_task", "independent_insight",
  "accepted_without_question", "questioned_suggestion", "verified_suggestion", "follow_up", "prompt_transfer",
];
export const findingLabel: Partial<Record<FindingKind, string>> = {
  concept_mention: "Concept mentioned",
  new_concept: "New to you",
  familiar_concept: "Already familiar",
  struggle: "Repeated struggle",
  repeated_question: "Asked more than once",
  misunderstanding: "Possible misunderstanding",
  delegated_task: "Delegated to AI",
  independent_insight: "Figured out yourself",
  accepted_without_question: "Accepted without questioning",
  questioned_suggestion: "You questioned it",
  verified_suggestion: "You verified it",
  follow_up: "Follow-up",
};
export const findingName = (k: FindingKind) => findingLabel[k] ?? words(k);

export function ConceptNames() {
  const concepts = useApi<Page<ConceptSummary>>("/knowledge/concepts", { limit: 500 });
  return (
    <datalist id="concept-slugs">
      {concepts.data?.items.map((c) => (
        <option key={c.slug} value={c.slug}>
          {c.name}
        </option>
      ))}
    </datalist>
  );
}

export function FindingItem({ f, showSource }: { f: Finding; showSource?: boolean }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();
  const change = async (body: Record<string, unknown>, done: string) => {
    const result = await action.run(() => patch<Finding>(`/findings/${f.id}`, body), done);
    if (result) {
      refreshPersonal();
      setEditing(false);
    }
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void change({ kind: data.get("kind"), text: String(data.get("text")).trim(), concept_slug: String(data.get("concept_slug")).trim() || null }, "Finding updated.");
  };
  const rejected = f.status === "rejected";

  return (
    <li className={rejected ? "finding rejected" : "finding"}>
      <p className="entry-meta">
        <span>{findingName(f.kind)}</span>
        <span>{f.confidence} confidence</span>
        <span>{words(f.status)}</span>
        {f.turn_idxs.length > 0 && <span>turn {f.turn_idxs.map((i) => i + 1).join(", ")}</span>}
        {showSource && f.conversation_id && <Link to={`/me/conversations/${f.conversation_id}`}>Open conversation</Link>}
      </p>
      <p>{f.text}</p>
      <p className="small muted">
        Why: {f.basis}
        {f.concept && (
          <>
            {" · "}
            <Link to={`/me/knowledge/${f.concept.slug}`}>{f.concept.name}</Link>
          </>
        )}
      </p>
      <div className="row">
        <button type="button" className="linkish" aria-expanded={editing} onClick={() => setEditing(!editing)}>
          {editing ? "Cancel" : "Edit"}
        </button>
        <button type="button" className="linkish" disabled={action.busy} onClick={() => void change({ status: rejected ? "confirmed" : "rejected" }, rejected ? "Finding restored." : "Finding rejected.")}>
          {rejected ? "Restore" : "Reject"}
        </button>
      </div>
      {editing && (
        <form className="form" onSubmit={submit}>
          <Field label="Kind">
            <select name="kind" defaultValue={f.kind}>
              {FINDING_KINDS.map((k) => (
                <option key={k} value={k}>
                  {findingName(k)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Concept">
            <input name="concept_slug" list="concept-slugs" defaultValue={f.concept?.slug ?? ""} />
          </Field>
          <Field label="Text" wide>
            <textarea name="text" rows={2} required maxLength={1000} defaultValue={f.text} />
          </Field>
          <FormError error={action.error} />
          <div className="form-actions">
            <button className="btn btn-primary" disabled={action.busy}>
              Save finding
            </button>
          </div>
        </form>
      )}
    </li>
  );
}
