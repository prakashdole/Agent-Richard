// Settings: profile, ranking, sources, paid processing, workspace and your data.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { download, patch, post } from "../lib/api";
import { domainLabel, fmtAgo, fmtDateTime, fmtNum, fmtUsd, now, today, words } from "../lib/format";
import { setTheme, setWorkspace, useTheme, useWorkspace, type Theme } from "../lib/prefs";
import { clearCache, invalidate, useApi } from "../lib/query";
import { useRefresh } from "../lib/refresh";
import { asList, type ConceptSummary, type FactorName, type Listish, type Page as Page_, type Settings as Data, type SourceStatus, type Usage } from "../lib/types";
import { Empty, Field, FormError, Load, Page, Scroller, Section, Segmented, useAction } from "../ui/ui";

type FullSettings = Data & { openreview_venue?: string | null; x_queries?: string[]; providers: { fireworks: { missing?: string[] } } };

const lines = (v: FormDataEntryValue | null) =>
  String(v ?? "")
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);

function xQueryNote(s: FullSettings): string {
  const most = s.providers.x?.max_usd_per_refresh;
  const cost = most === null || most === undefined ? "The cost of a refresh is unknown until a price per post read is set." : `One refresh costs at most ${fmtUsd(most)}.`;
  return `X reads at most 3 queries a refresh. ${cost} Blank lines are ignored.`;
}

const list = (v: FormDataEntryValue | null) =>
  String(v ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

function useSave() {
  const action = useAction();
  const save = async (body: Record<string, unknown>, done = "Saved.") => {
    const ok = await action.run(() => patch<Data>("/settings", body), done);
    if (ok) invalidate("/settings", "/home", "/intel", "/analytics", "/knowledge", "/connect");
    return !!ok;
  };
  return { ...action, save };
}

function SettingsForm({ title, id, collect, children }: { title: string; id?: string; collect: (data: FormData) => Record<string, unknown>; children: ReactNode }) {
  const s = useSave();
  return (
    <Section title={title} id={id}>
      <form
        className="form"
        onSubmit={(e) => {
          e.preventDefault();
          void s.save(collect(new FormData(e.currentTarget)));
        }}
      >
        {children}
        <FormError error={s.error} />
        <div className="form-actions">
          <button className="btn btn-primary" disabled={s.busy}>
            Save
          </button>
        </div>
      </form>
    </Section>
  );
}

export function Settings() {
  const q = useApi<FullSettings>("/settings");
  const theme = useTheme();
  const ready = !!q.data;
  // Jump to "#sources" or "#workspace" once the sections above have their height.
  useEffect(() => {
    if (window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, [ready]);
  return (
    <Page title="Settings" narrow>
      <Section title="Appearance">
        <Segmented<Theme> label="Theme" value={theme} onChange={setTheme} options={[{ value: "auto", label: "Follow system" }, { value: "light", label: "Paper" }, { value: "dark", label: "Night desk" }]} />
      </Section>
      <Workspace />
      <Load q={q} lines={10}>
        {(s) => <Preferences s={s} />}
      </Load>
      <Sources />
      <Load q={q} lines={2}>
        {(s) => <Providers s={s} />}
      </Load>
      <DataControls />
    </Page>
  );
}

function Workspace() {
  const workspace = useWorkspace();
  return (
    <div id="workspace">
      <Section title="Workspace">
        <p>
          The sample workspace is filled with fictional data in its own database. Nothing you do there touches your records or statistics. You are in <strong>{workspace === "sample" ? "the sample workspace" : "your own workspace"}</strong>.
        </p>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setWorkspace(workspace === "sample" ? "owner" : "sample");
            clearCache();
          }}
        >
          {workspace === "sample" ? "Back to my workspace" : "Open the sample workspace"}
        </button>
      </Section>
    </div>
  );
}

const FACTORS: FactorName[] = ["global_importance", "personal_relevance", "novelty", "credibility", "practical_usefulness", "technical_significance", "business_relevance", "urgency"];

/** Choose concepts by name; the settings still store their ids. */
function TopicPicker({ chosen }: { chosen: string[] }) {
  const concepts = useApi<Page_<ConceptSummary>>("/knowledge/concepts", { limit: 500 });
  const [slugs, setSlugs] = useState(chosen);
  const [term, setTerm] = useState("");
  const all = concepts.data?.items ?? [];
  const name = (slug: string) => all.find((c) => c.slug === slug)?.name ?? slug;
  const match = all.find((c) => c.name.toLowerCase() === term.trim().toLowerCase() || c.slug === term.trim().toLowerCase());
  const add = () => {
    if (!match) return;
    if (!slugs.includes(match.slug)) setSlugs([...slugs, match.slug]);
    setTerm("");
  };
  return (
    <fieldset className="field-wide">
      <legend>Followed topics</legend>
      {slugs.length ? (
        <ul className="chips" aria-label="Followed topics">
          {slugs.map((slug) => (
            <li key={slug}>
              <input type="hidden" name="followed_topics" value={slug} />
              {name(slug)}
              <button type="button" className="chip-remove" aria-label={`Stop following ${name(slug)}`} onClick={() => setSlugs(slugs.filter((x) => x !== slug))}>
                ×
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="small muted">You follow no topics yet.</p>
      )}
      <div className="row">
        <label className="field field-inline">
          <span className="field-label">Add a topic by name</span>
          <input
            list="topic-names"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter") return;
              e.preventDefault();
              add();
            }}
          />
        </label>
        <button type="button" className="btn" onClick={add} disabled={!match}>
          Add topic
        </button>
      </div>
      <datalist id="topic-names">
        {all
          .filter((c) => !slugs.includes(c.slug))
          .map((c) => (
            <option key={c.slug} value={c.name} />
          ))}
      </datalist>
      <small>Press Save below to keep your changes.</small>
    </fieldset>
  );
}

function Preferences({ s }: { s: FullSettings }) {
  const save = useSave();
  return (
    <>
      <SettingsForm title="Profile and interests" collect={(d) => ({ display_name: String(d.get("display_name")).trim(), timezone: String(d.get("timezone")).trim(), interests: list(d.get("interests")), followed_topics: d.getAll("followed_topics").map(String) })}>
        <Field label="Name">
          <input name="display_name" defaultValue={s.display_name} maxLength={80} />
        </Field>
        <Field label="Timezone">
          <input name="timezone" defaultValue={s.timezone} list="timezones" required />
        </Field>
        <datalist id="timezones">
          {Intl.supportedValuesOf("timeZone").map((z) => (
            <option key={z} value={z} />
          ))}
        </datalist>
        <Field label="Interests (comma separated)" wide>
          <input name="interests" defaultValue={s.interests.join(", ")} placeholder="inference, speculative decoding, agents" />
        </Field>
        <TopicPicker key={s.followed_topics.join()} chosen={s.followed_topics} />
      </SettingsForm>

      <SettingsForm
        title="Your startup and tools"
        collect={(d) => ({ startup: { name: String(d.get("startup_name")).trim(), focus: list(d.get("startup_focus")) }, used_models: list(d.get("used_models")), used_providers: list(d.get("used_providers")) })}
      >
        <Field label="Startup name">
          <input name="startup_name" defaultValue={s.startup.name} />
        </Field>
        <Field label="Focus (comma separated)">
          <input name="startup_focus" defaultValue={s.startup.focus.join(", ")} />
        </Field>
        <Field label="Models you use" hint="Used to spot replacements and price changes." wide>
          <input name="used_models" defaultValue={s.used_models.join(", ")} />
        </Field>
        <Field label="API providers you use" wide>
          <input name="used_providers" defaultValue={s.used_providers.join(", ")} />
        </Field>
      </SettingsForm>

      <SettingsForm title="Curriculum" collect={(d) => ({ curriculum: d.getAll("domain").map(String) })}>
        <fieldset className="picker field-wide">
          <legend>Domains counted in your coverage figures</legend>
          {Object.entries(domainLabel).map(([id, label]) => (
            <label key={id} className="check">
              <input type="checkbox" name="domain" value={id} defaultChecked={s.curriculum.includes(id)} /> {label}
            </label>
          ))}
          {/* Single concepts chosen elsewhere are preserved. */}
          {s.curriculum
            .filter((c) => !(c in domainLabel))
            .map((c) => (
              <input key={c} type="hidden" name="domain" value={c} />
            ))}
        </fieldset>
      </SettingsForm>

      <SettingsForm
        title="Ranking weights"
        collect={(d) => ({
          ranking_weights: Object.fromEntries(FACTORS.map((f) => [f, Number(d.get(f))])),
          briefing_weights: { global: Number(d.get("w_global")), personal: Number(d.get("w_personal")) },
        })}
      >
        <p className="field-wide small muted">How much each factor counts when developments are sorted. Levels and reasons are always shown.</p>
        {FACTORS.map((f) => (
          <Field key={f} label={words(f)}>
            <input type="number" name={f} min={0} step="any" required defaultValue={s.ranking_weights[f] ?? 0} />
          </Field>
        ))}
        <Field label="Briefing: industry weight">
          <input type="number" name="w_global" min={0} step="any" required defaultValue={s.briefing_weights.global} />
        </Field>
        <Field label="Briefing: your weight">
          <input type="number" name="w_personal" min={0} step="any" required defaultValue={s.briefing_weights.personal} />
        </Field>
      </SettingsForm>

      <Section title="Background updates">
        <label className="check">
          <input type="checkbox" checked={s.background_updates} disabled={save.busy} onChange={(e) => void save.save({ background_updates: e.target.checked })} /> Refresh sources automatically while Richard is running
        </label>
        <SettingsForm
          title="Schedule and searches"
          collect={(d) => ({ refresh_interval_minutes: Number(d.get("interval")), ...("openreview_venue" in s ? { openreview_venue: String(d.get("venue")).trim() || null, x_queries: lines(d.get("x_queries")) } : {}) })}
        >
          <Field label="Minutes between refreshes">
            <input type="number" name="interval" min={15} max={10080} required defaultValue={s.refresh_interval_minutes} />
          </Field>
          {"openreview_venue" in s && (
            <>
              <Field label="OpenReview venue (optional)">
                <input name="venue" defaultValue={s.openreview_venue ?? ""} />
              </Field>
              <Field label="X search queries, one per line" hint={xQueryNote(s)} wide>
                <textarea name="x_queries" className="mono queries" rows={10} spellCheck={false} defaultValue={(s.x_queries ?? []).join("\n\n")} />
              </Field>
            </>
          )}
        </SettingsForm>
      </Section>
    </>
  );
}

const STATE_LABEL: Record<SourceStatus["state"], string> = {
  ok: "OK",
  stale: "Stale",
  failing: "Failing",
  disabled: "Disabled",
  not_configured: "Not configured",
  never_run: "Never run",
  running: "Refreshing",
  blocked: "Blocked",
};

function Sources() {
  const q = useApi<Listish<SourceStatus>>("/sources");
  const refresh = useRefresh();
  const action = useAction();
  const update = async (id: string, body: Record<string, unknown>) => {
    const ok = await action.run(() => patch(`/sources/${id}`, body));
    if (ok) invalidate("/sources", "/home", "/intel");
  };
  return (
    <div id="sources">
      <Section
        title="Sources"
        actions={
          <button type="button" className="btn" disabled={refresh.running} onClick={() => void refresh.run()}>
            {refresh.running ? "Refreshing…" : "Refresh all due"}
          </button>
        }
      >
        <p className="small muted">Keys are read from the server's environment and never shown here. No source uses Instagram.</p>
        <Load q={q} empty={(d) => !asList(d).length} emptyView={<Empty>No sources are registered.</Empty>}>
          {(d) => (
            <Scroller label="Sources">
              <table className="sources">
                <thead>
                  <tr>
                    <th scope="col">Source</th>
                    <th scope="col">State</th>
                    <th scope="col">Last success</th>
                    <th scope="col">Next attempt</th>
                    <th scope="col">Enabled</th>
                    <th scope="col">Muted</th>
                    <th scope="col">
                      <span className="sr-only">Refresh</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {asList(d).map((s) => (
                    <tr key={s.id} data-source={s.id}>
                      <th scope="row">
                        {s.name}
                        <small>
                          {words(s.category)} · {fmtNum(s.item_count, 0)} items, {s.items_last_24h} in 24 h
                        </small>
                      </th>
                      <td data-label="State">
                        <span className={`state state-${s.state}`}>{STATE_LABEL[s.state]}</span>
                        {s.reason && <small>{s.reason}</small>}
                        {s.last_error && s.last_error.message !== s.reason && <small className="warn">{s.last_error.message}</small>}
                        {!s.reason && s.requires_key && !s.configured && <small>Needs a key in the server's environment.</small>}
                      </td>
                      <td data-label="Last success" className="mono">{s.last_success_at ? fmtAgo(s.last_success_at) : <span className="muted">never</span>}</td>
                      <td data-label="Next attempt" className="mono">{s.next_attempt_at && s.enabled ? (Date.parse(s.next_attempt_at) <= now().getTime() ? "due" : fmtDateTime(s.next_attempt_at)) : <span className="muted">none</span>}</td>
                      <td data-label="Enabled">
                        <input type="checkbox" aria-label={`Enable ${s.name}`} checked={s.enabled} disabled={action.busy} onChange={(e) => void update(s.id, { enabled: e.target.checked })} />
                      </td>
                      <td data-label="Muted">
                        <input type="checkbox" aria-label={`Mute ${s.name}`} checked={s.muted} disabled={action.busy} onChange={(e) => void update(s.id, { muted: e.target.checked })} />
                      </td>
                      <td>
                        <button type="button" className="linkish" disabled={refresh.running || !s.enabled || !s.configured || s.state === "blocked"} onClick={() => void refresh.run(`/sources/${s.id}/refresh`)}>
                          Refresh<span className="sr-only"> {s.name}</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Scroller>
          )}
        </Load>
        <FormError error={action.error} />
      </Section>
    </div>
  );
}

const providerName = (id: string) => (id === "x" ? "X" : words(id));

/** X bills every post it returns, so it has its own cap (decision D12). */
function XSpending({ x }: { x: FullSettings["providers"]["x"] }) {
  if (!x) return null;
  return (
    <Section title="X spending">
      <p>X charges for every post read. A refresh is refused unless a price, its check date and a monthly cap are all set. Pasted links always work and cost nothing.</p>
      <dl className="facts">
        <div>
          <dt>X search</dt>
          <dd>
            {x.enabled ? "On" : "Off"}
            {!!x.missing.length && <small>Missing: {x.missing.join(", ")}</small>}
          </dd>
        </div>
        <div>
          <dt>Price per post read</dt>
          <dd>{x.rates.usd_per_post_read === null ? <span className="muted">unknown</span> : `${fmtUsd(x.rates.usd_per_post_read)}, checked ${x.rates.checked_on ?? "never"}`}</dd>
        </div>
        <div>
          <dt>Spending cap this month</dt>
          <dd>
            {fmtUsd(x.spent_this_month_usd)} of {fmtUsd(x.monthly_cap_usd)}
            {x.monthly_cap_usd === 0 && <small>A cap of zero means no paid calls. Set RICHARD_X_MONTHLY_CAP_USD to change it.</small>}
            {x.unknown_charges > 0 && <small className="warn">{x.unknown_charges} calls with unknown cost</small>}
          </dd>
        </div>
        <div>
          <dt>Each refresh</dt>
          <dd>
            {x.queries} {x.queries === 1 ? "query" : "queries"}
            <small>{x.max_usd_per_refresh === null ? "Cost unknown until the price is set." : `At most ${fmtUsd(x.max_usd_per_refresh)} per refresh.`}</small>
          </dd>
        </div>
      </dl>
    </Section>
  );
}

function Providers({ s }: { s: FullSettings }) {
  const save = useSave();
  const usage = useApi<Usage>("/usage");
  const f = s.providers.fireworks;
  return (
    <>
      <Section title="External processing">
        <p>Everything is analysed by local rules. Fireworks is an optional second pass. It is off unless you turn it on, shows you the exact text first, and stops at your spending cap.</p>
        <label className="check">
          <input type="checkbox" checked={s.external_processing} disabled={save.busy} onChange={(e) => void save.save({ external_processing: e.target.checked }, e.target.checked ? "External processing turned on." : "External processing turned off.")} /> Allow external processing
        </label>
        <dl className="facts">
          <div>
            <dt>Fireworks</dt>
            <dd>
              {f.configured ? (f.enabled ? "Configured and enabled" : "Configured, not enabled") : "Not configured"}
              {!!f.missing?.length && <small>Missing: {f.missing.join(", ")}</small>}
            </dd>
          </div>
          <div>
            <dt>Models</dt>
            <dd>{[f.models.conversation, f.models.paper].filter(Boolean).join(", ") || <span className="muted">none set</span>}</dd>
          </div>
          <div>
            <dt>Rates per 1M tokens</dt>
            <dd>{f.rates.input_per_m !== null && f.rates.output_per_m !== null ? `${fmtUsd(f.rates.input_per_m)} in, ${fmtUsd(f.rates.output_per_m)} out, checked ${f.rates.checked_on ?? "never"}` : <span className="muted">unknown</span>}</dd>
          </div>
          <div>
            <dt>Spending cap this month</dt>
            <dd>
              {fmtUsd(f.spent_this_month_usd)} of {fmtUsd(f.monthly_cap_usd)}
              {f.monthly_cap_usd === 0 && <small>A cap of zero means no paid calls. Set RICHARD_MONTHLY_CAP_USD to change it.</small>}
              {f.unknown_charges > 0 && <small className="warn">{f.unknown_charges} calls with unknown cost</small>}
            </dd>
          </div>

          <div>
            <dt>Reddit</dt>
            <dd>{s.social.reddit.mode === "oauth" ? "Official API, with your own app" : s.social.reddit.mode === "rss" ? "Public feeds" : "Not configured. Paste links instead."}</dd>
          </div>
        </dl>
      </Section>
      <XSpending x={s.providers.x} />
      <Section title="API usage">
        <Load q={usage}>
          {(u) => (
            <>
              <p>
                {u.month}: {fmtUsd(u.spent_usd)} spent, {fmtUsd(u.remaining_usd)} left of {fmtUsd(u.monthly_cap_usd)}.
              </p>
              <Scroller label="Spending by provider">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Provider</th>
                      <th scope="col" className="num">Spent</th>
                      <th scope="col" className="num">Cap</th>
                      <th scope="col" className="num">Left</th>
                      {u.unknown_charges > 0 && <th scope="col" className="num">Unknown cost</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(u.providers).map(([name, p]) => (
                      <tr key={name}>
                        <th scope="row">{providerName(name)}</th>
                        <td className="num">{fmtUsd(p.spent_usd)}</td>
                        <td className="num">{fmtUsd(p.monthly_cap_usd)}</td>
                        <td className="num">{fmtUsd(p.remaining_usd)}</td>
                        {u.unknown_charges > 0 && <td className="num">{p.unknown_charges}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Scroller>
              {u.entries.length > 0 && (
                <Scroller label="Paid calls">
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">When</th>
                        <th scope="col">Provider and task</th>
                        <th scope="col">Model</th>
                        <th scope="col" className="num">Posts read</th>
                        <th scope="col" className="num">Cost</th>
                      </tr>
                    </thead>
                    <tbody>
                      {u.entries.slice(0, 20).map((e) => (
                        <tr key={e.id}>
                          <th scope="row">{fmtDateTime(e.created_at)}</th>
                          <td>
                            {providerName(e.provider)}
                            {e.task && `, ${words(e.task).toLowerCase()}`}
                          </td>
                          <td>{e.model}</td>
                          <td className="num">{e.posts_read}</td>
                          <td className="num">{e.unknown_cost ? "unknown" : fmtUsd(e.actual_usd ?? e.reserved_usd)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </Scroller>
              )}
              {u.sources.some((x) => x.requests_today) && (
                <ul className="lines small">
                  {u.sources
                    .filter((x) => x.requests_today)
                    .map((x) => (
                      <li key={x.source_id}>
                        {x.name}: {x.requests_today} requests today
                      </li>
                    ))}
                </ul>
              )}
            </>
          )}
        </Load>
      </Section>
    </>
  );
}

const SCOPES: [string, string][] = [
  ["conversations", "Conversations and their findings"],
  ["activities", "Activities"],
  ["projects", "Projects"],
  ["experiments", "Experiments"],
  ["resources", "Library"],
  ["knowledge", "Knowledge evidence and overrides"],
  ["personal", "Everything personal"],
  ["intel", "Collected AI intelligence"],
  ["all", "Everything"],
];

function DataControls() {
  const exporting = useAction();
  const restoring = useAction();
  const deleting = useAction();
  const [confirm, setConfirm] = useState("");
  const [scope, setScope] = useState("conversations");
  const [affected, setAffected] = useState<Record<string, number> | null>(null);

  const encrypted = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const passphrase = String(new FormData(form).get("passphrase"));
    await exporting.run(() => download("POST", "/export", `richard-${today()}.richard`, { passphrase }), "Encrypted archive downloaded.");
    form.reset();
  };
  const restore = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const file = data.get("archive") as File;
    const ok = await restoring.run(async () => {
      let archive: unknown;
      try {
        archive = JSON.parse(await file.text());
      } catch {
        throw new Error("That file is not a Richard archive.");
      }
      return post("/restore", { archive, passphrase: data.get("passphrase"), confirm: data.get("confirm") });
    }, "Restored.");
    if (ok !== undefined) {
      form.reset();
      clearCache();
    }
  };
  const remove = async (event: FormEvent) => {
    event.preventDefault();
    const result = await deleting.run(() => post<{ affected: Record<string, number> }>("/delete", { scope, confirm }), "Deleted.");
    if (result) {
      setAffected(result.affected);
      setConfirm("");
      clearCache();
    }
  };

  return (
    <>
      <Section title="Export">
        <p className="small muted">Exports contain your records and notes. They never contain keys.</p>
        <button type="button" className="btn" disabled={exporting.busy} onClick={() => void exporting.run(() => download("GET", "/export", `richard-${today()}.json`), "Export downloaded.")}>
          Download JSON export
        </button>
        <form className="form" onSubmit={encrypted}>
          <Field label="Passphrase for an encrypted copy (12 characters or more)" wide>
            <input type="password" name="passphrase" minLength={12} maxLength={200} required autoComplete="new-password" />
          </Field>
          <div className="form-actions">
            <button className="btn" disabled={exporting.busy}>
              Download encrypted archive
            </button>
          </div>
        </form>
        <FormError error={exporting.error} />
      </Section>
      <Section title="Restore">
        <form className="form" onSubmit={restore}>
          <Field label="Encrypted archive" wide>
            <input type="file" name="archive" required accept=".richard,.json" />
          </Field>
          <Field label="Passphrase">
            <input type="password" name="passphrase" required autoComplete="current-password" />
          </Field>
          <Field label="Type RESTORE to confirm">
            <input name="confirm" required pattern="RESTORE" autoComplete="off" />
          </Field>
          <FormError error={restoring.error} />
          <div className="form-actions">
            <button className="btn" disabled={restoring.busy}>
              Restore
            </button>
          </div>
        </form>
      </Section>
      <Section title="Delete data">
        <form className="form" onSubmit={remove}>
          <Field label="What to delete">
            <select value={scope} onChange={(e) => setScope(e.target.value)}>
              {SCOPES.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Type DELETE to confirm">
            <input value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" />
          </Field>
          <FormError error={deleting.error} />
          <div className="form-actions">
            <button className="btn btn-danger" disabled={deleting.busy || confirm !== "DELETE"}>
              Delete permanently
            </button>
          </div>
        </form>
        {affected && (
          <p role="status">
            Removed:{" "}
            {Object.entries(affected)
              .filter(([, n]) => n)
              .map(([k, n]) => `${fmtNum(n, 0)} ${words(k).toLowerCase()}`)
              .join(", ") || "nothing, it was already empty"}
            .
          </p>
        )}
      </Section>
    </>
  );
}
