// Projects: status, decisions, problems, commits, experiments and what in AI affects them.
import { useState, type FormEvent } from "react";
import { del, patch, post } from "../../lib/api";
import { fmtDay, fmtPct, fmtUsd, plural, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { useRefresh } from "../../lib/refresh";
import { Link, navigate } from "../../lib/router";
import { openCapture } from "../../lib/shell";
import type { Page as List, Project, ProjectDetail, ProjectEvent } from "../../lib/types";
import { DevEntry } from "../../ui/dev";
import { ConfirmButton, Empty, External, Field, FormError, Load, Page, Scroller, Section, show, useAction } from "../../ui/ui";
import { ConversationRow } from "./conversations";
import { ProjectForm, refreshPersonal } from "./forms";

const STATUS: [Project["status"], string][] = [
  ["active", "Active"],
  ["idea", "Ideas"],
  ["completed", "Completed"],
  ["abandoned", "Abandoned"],
];

const share = (p: Project) =>
  p.ai_share.owner_value !== null ? `${fmtPct(p.ai_share.owner_value)} AI (your figure)` : p.ai_share.estimate !== null ? `${fmtPct(p.ai_share.estimate)} AI (estimate)` : "AI share unknown";

export function Projects() {
  const q = useApi<List<Project>>("/projects", { limit: 200 });
  return (
    <Page
      title="Projects"
      actions={
        <button type="button" className="btn btn-primary" onClick={() => openCapture("project")}>
          Add project
        </button>
      }
    >
      <Load q={q} empty={(d) => !d.items.length} emptyView={<Empty>No projects yet. Add one with its technologies and repositories so AI news can be matched to it.</Empty>}>
        {(d) =>
          STATUS.map(([status, title]) => {
            const items = d.items.filter((p) => p.status === status);
            if (!items.length) return null;
            return (
              <Section key={status} title={title} count={items.length}>
                <ul className="ledger">
                  {items.map((p) => (
                    <li key={p.id} className="entry">
                      <p className="entry-meta">
                        {p.stage && <span>{p.stage}</span>}
                        <span>{p.last_activity_at ? `last activity ${fmtDay(p.last_activity_at)}` : "no activity yet"}</span>
                        <span>{share(p)}</span>
                      </p>
                      <h3>
                        <Link to={`/me/projects/${p.id}`}>{p.name}</Link>
                      </h3>
                      {p.description && <p className="entry-summary">{p.description}</p>}
                      <p className="small muted">
                        {[p.technologies.join(", "), p.open_problems && plural(p.open_problems, "open problem"), p.pending_decisions && plural(p.pending_decisions, "pending decision"), p.experiments && plural(p.experiments, "experiment")]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                    </li>
                  ))}
                </ul>
              </Section>
            );
          })
        }
      </Load>
    </Page>
  );
}

export function ProjectView({ id }: { id: string }) {
  const q = useApi<ProjectDetail>(`/projects/${id}`);
  if (!q.data)
    return (
      <Page title="Project">
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  return <Detail p={q.data} />;
}

const EVENT_KINDS = ["decision", "pending_decision", "problem", "note", "milestone"];

function Detail({ p }: { p: ProjectDetail }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();
  const sync = useRefresh();

  const addEvent = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const kind = String(data.get("kind"));
    const ok = await action.run(
      () => post(`/projects/${p.id}/events`, { kind, title: data.get("title"), details: String(data.get("details")).trim() || null, state: kind === "problem" || kind === "pending_decision" ? "open" : null }),
      "Added to the project.",
    );
    if (ok) {
      form.reset();
      refreshPersonal();
    }
  };
  const resolve = (e: ProjectEvent) => void action.run(() => patch(`/projects/${p.id}/events/${e.id}`, { state: e.state === "done" ? "open" : "done" })).then(refreshPersonal);

  return (
    <Page
      title={p.name}
      meta={[words(p.status), p.stage, p.started_at && `started ${fmtDay(p.started_at, true)}`, share(p)].filter(Boolean).join(" · ")}
      actions={
        <>
          <button type="button" className="btn" aria-expanded={editing} onClick={() => setEditing(!editing)}>
            {editing ? "Close" : "Edit"}
          </button>
          <ConfirmButton
            label="Delete"
            confirm="Delete project and its history?"
            disabled={action.busy}
            onConfirm={() =>
              void action.run(() => del(`/projects/${p.id}`), "Project deleted.").then(() => {
                refreshPersonal();
                navigate("/me/projects");
              })
            }
          />
        </>
      }
    >
      {editing && <ProjectForm initial={p} onDone={() => setEditing(false)} />}
      {p.description && <p>{p.description}</p>}
      <p className="small muted">{p.technologies.length ? p.technologies.join(", ") : "No technologies listed."}</p>
      {p.concepts.length > 0 && (
        <p className="chips">
          {p.concepts.map((c) => (
            <Link key={c.slug} to={`/me/knowledge/${c.slug}`}>
              {c.name}
            </Link>
          ))}
        </p>
      )}
      <p className="small muted">{p.ai_share.basis}</p>

      <Section title="What in AI affects this">
        {p.affecting.length ? (
          <div className="ledger">
            {p.affecting.map((a) => (
              <DevEntry key={a.development.id} dev={a.development} reason={a.reason} compact />
            ))}
          </div>
        ) : (
          <Empty>Nothing in the current AI news matches this project's technologies or problems.</Empty>
        )}
      </Section>

      <Section title="Decisions and problems">
        {p.events.length ? (
          <ul className="ledger">
            {p.events.map((e) => (
              <li key={e.id} className="entry">
                <p className="entry-meta">
                  <time dateTime={e.at}>{fmtDay(e.at)}</time>
                  <span>{words(e.kind)}</span>
                  {e.state && <span>{words(e.state)}</span>}
                </p>
                <h3>{e.title}</h3>
                {e.details && <p className="entry-summary">{e.details}</p>}
                {(e.kind === "problem" || e.kind === "pending_decision") && (
                  <button type="button" className="linkish" disabled={action.busy} onClick={() => resolve(e)}>
                    {e.state === "done" ? "Reopen" : "Mark done"}
                  </button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No decisions or problems recorded.</Empty>
        )}
        <form className="form" onSubmit={addEvent}>
          <Field label="Add">
            <select name="kind">
              {EVENT_KINDS.map((k) => (
                <option key={k} value={k}>
                  {words(k)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Title">
            <input name="title" required maxLength={300} />
          </Field>
          <Field label="Details (optional)" wide>
            <input name="details" maxLength={5000} />
          </Field>
          <FormError error={action.error} />
          <div className="form-actions">
            <button className="btn" disabled={action.busy}>
              Add to project
            </button>
          </div>
        </form>
      </Section>

      <Section
        title="Recent commits"
        actions={
          p.repos.length > 0 && (
            <button type="button" className="btn btn-quiet" disabled={sync.running} onClick={() => void sync.run(`/projects/${p.id}/sync`).then(refreshPersonal)}>
              {sync.running ? "Syncing…" : "Sync from GitHub"}
            </button>
          )
        }
      >
        {p.repos.length === 0 ? (
          <Empty>No repository is linked. Edit the project and add owner/name to show public commits.</Empty>
        ) : p.commits.length ? (
          <ul className="lines">
            {p.commits.slice(0, 20).map((c) => (
              <li key={c.sha}>
                <span className="mono small muted">{fmtDay(c.committed_at)}</span> <External url={c.url}>{c.message.split("\n")[0]}</External> <span className="mono small muted">{c.sha.slice(0, 7)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No commits synced from {p.repos.join(", ")} yet.</Empty>
        )}
      </Section>

      <Section title="Experiments" more={{ to: "/me/experiments", label: "All experiments" }}>
        {p.experiments_list.length ? (
          <Scroller label="Project experiments">
            <table>
              <thead>
                <tr>
                  <th scope="col">Experiment</th>
                  <th scope="col">Outcome</th>
                  <th scope="col" className="num">Tokens/s</th>
                  <th scope="col" className="num">Cost per 1M</th>
                </tr>
              </thead>
              <tbody>
                {p.experiments_list.map((e) => (
                  <tr key={e.id}>
                    <th scope="row">
                      <Link to={`/me/experiments/${e.id}`}>{e.title}</Link>
                    </th>
                    <td>{words(e.status)}</td>
                    <td className="num">{show(e.aggregate_tps)}</td>
                    <td className="num">{show(e.cost_per_million_tokens, fmtUsd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroller>
        ) : (
          <Empty>No experiments are linked to this project.</Empty>
        )}
      </Section>

      {p.conversations.length > 0 && (
        <Section title="Conversations about it" count={p.conversations.length}>
          <ul className="ledger">
            {p.conversations.map((c) => (
              <ConversationRow key={c.id} c={c} />
            ))}
          </ul>
        </Section>
      )}

      {p.history.length > 0 && (
        <Section title="History">
          <ul className="lines">
            {p.history.map((h, i) => (
              <li key={`${h.at}-${i}`}>
                <span className="mono small muted">{fmtDay(h.at)}</span> {h.change}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </Page>
  );
}
