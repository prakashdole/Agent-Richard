// Models: every fact with its source and retrieval date; unknown stays unknown.
import { useState, type FormEvent, type ReactNode } from "react";
import { patch } from "../../lib/api";
import { fmtCompact, fmtDay, fmtNum, fmtUsd, plural, words } from "../../lib/format";
import { invalidate, useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import { usePreviousVisit } from "../../lib/visit";
import { asList, type Benchmark, type Company, type Fact, type Listish, type ModelDetail, type ModelSummary, type Page as List } from "../../lib/types";
import { DevEntry, mark } from "../../ui/dev";
import { Empty, External, Field, FormError, Load, Page, Scroller, SearchBox, Section, Segmented, Select, show, Unknown, useAction } from "../../ui/ui";
import { Credits } from "./credits";
import { PriceTable } from "./pricing";

export function ModelTable({ models, label, markNew = false }: { models: ModelSummary[]; label: string; markNew?: boolean }) {
  const marking = !!usePreviousVisit() && markNew;
  return (
    <Scroller label={label}>
      <table>
        <thead>
          <tr>
            <th scope="col">Model</th>
            <th scope="col">Developer</th>
            <th scope="col">Released</th>
            <th scope="col">Architecture</th>
            <th scope="col" className="num">Context</th>
            <th scope="col" className="num">Input per 1M</th>
            <th scope="col" className="num">Output per 1M</th>
            <th scope="col">Weights</th>
          </tr>
        </thead>
        <tbody>
          {models.map((m) => (
            <tr key={m.id}>
              <th scope="row">
                <Link to={`/ai/models/${m.id}`}>
                  <span className={marking && m.is_new_since_visit ? "hl" : undefined}>{m.name}</span>
                </Link>
                {m.categories.length > 0 && <small>{m.categories.map(words).join(", ")}</small>}
                {m.community && <small className="community">Community upload</small>}
              </th>
              <td>{show(m.developer)}</td>
              <td className="mono">{show(m.release_date, (d) => fmtDay(d))}</td>
              <td>{show(m.architecture)}</td>
              <td className="num">{show(m.context_input_tokens, fmtCompact)}</td>
              <td className="num">{show(m.input_per_m, fmtUsd)}</td>
              <td className="num">{show(m.output_per_m, fmtUsd)}</td>
              <td>{show(m.open_weights, (v) => (v ? "Open" : "Closed"))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Scroller>
  );
}

const CATEGORIES = ["proprietary", "open_weight", "reasoning", "coding", "small", "multimodal", "image", "video", "audio", "embedding", "reranker", "world", "robotics", "experimental"];

export function Models() {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const companies = useApi<Listish<Company>>("/intel/companies", { limit: 200 });
  // Lab releases and community uploads are kept apart; labs show first.
  const from = f("from") || "lab";
  const q = useApi<List<ModelSummary>>("/intel/models", { q: f("q"), company: f("company"), category: f("category"), community: from === "all" ? "" : from === "community" ? "1" : "0", sort: f("sort") || "newest", limit: 100, cursor: f("cursor") });
  const filtered = !!(f("q") || f("company") || f("category"));
  return (
    <Page title="Models">
      <div className="filters">
        <Segmented label="Published by" value={from} onChange={(v) => set({ from: v === "lab" ? null : v, cursor: null })} options={[{ value: "lab", label: "Lab releases" }, { value: "community", label: "Community uploads" }, { value: "all", label: "Both" }]} />
        <SearchBox label="Name" value={f("q")} onCommit={(v) => set({ q: v, cursor: null })} />
        <Select label="Company" value={f("company")} onChange={(company) => set({ company, cursor: null })} all="Any company" options={asList(companies.data).map((c): [string, string] => [c.id, c.name])} />
        <Select label="Category" value={f("category")} onChange={(category) => set({ category, cursor: null })} all="Any category" options={CATEGORIES.map((c): [string, string] => [c, words(c)])} />
      </div>
      <Load q={q} empty={(d) => !d.items.length} emptyView={<Empty>{filtered ? "No model matches these filters." : from === "community" ? "No community uploads recorded." : "No lab releases recorded yet. They are added from releases and announcements, with the source kept for every fact."}</Empty>}>
        {(d) => (
          <>
            <p className="small muted">{plural(d.total ?? d.items.length, "model")}. A dash means unknown.</p>
            <ModelTable models={d.items} label="Models" markNew />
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

function FactRow<T>({ label, fact, format }: { label: string; fact: Fact<T>; format?: (v: T) => ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>
        {fact.value === null ? (
          <Unknown />
        ) : (
          <>
            <span>{format ? format(fact.value) : String(fact.value)}</span>
            <small>
              {fact.kind && `${words(fact.kind)} · `}
              <External url={fact.source_url}>{fact.source_name ?? "source"}</External>
              {fact.retrieved_at && `, retrieved ${fmtDay(fact.retrieved_at)}`}
            </small>
          </>
        )}
      </dd>
    </div>
  );
}

export function ModelView({ id }: { id: string }) {
  const q = useApi<ModelDetail>(`/intel/models/${id}`);
  if (!q.data)
    return (
      <Page title="Model">
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  return <Detail m={q.data} />;
}

const yes = (v: boolean) => (v ? "Yes" : "No");
const tokens = (v: number) => `${fmtNum(v, 0)} tokens`;
const billions = (v: number) => `${fmtNum(v)} billion`;

function Detail({ m }: { m: ModelDetail }) {
  const benchmarks = useApi<List<Benchmark>>("/intel/benchmarks", { limit: 200 });
  const benchmarkName = (id: string) => benchmarks.data?.items.find((b) => b.id === id)?.name ?? words(id);
  return (
    <Page
      title={m.name}
      meta={[m.developer, m.release_date && `released ${fmtDay(m.release_date, true)}`, m.categories.map(words).join(", ")].filter(Boolean).join(" · ")}
      actions={
        <>
          <button type="button" className="btn" aria-pressed={m.marks.saved} onClick={() => void mark("model", m.id, { saved: !m.marks.saved })}>
            {m.marks.saved ? "Saved" : "Save"}
          </button>
          <Link className="btn" to={`/ai/benchmarks?models=${[m.id, m.previous_model?.id].filter(Boolean).join(",")}`}>
            {m.previous_model ? `Compare with ${m.previous_model.name}` : "Compare benchmarks"}
          </Link>
        </>
      }
    >
      <Section title="Identity and architecture">
        <dl className="facts">
          <FactRow label="Version" fact={m.version} />
          <FactRow label="Released" fact={m.release} format={(v) => fmtDay(v, true)} />
          <FactRow label="Architecture" fact={m.architecture_fact} />
          <FactRow label="Total parameters" fact={m.params_total_b} format={billions} />
          <FactRow label="Active parameters" fact={m.params_active_b} format={billions} />
          <FactRow label="Maximum input" fact={m.context_input} format={tokens} />
          <FactRow label="Maximum output" fact={m.context_output} format={tokens} />
        </dl>
      </Section>
      <Section title="Capabilities">
        <dl className="facts">
          <FactRow label="Text" fact={m.capabilities.text} format={yes} />
          <FactRow label="Vision" fact={m.capabilities.vision} format={yes} />
          <FactRow label="Audio" fact={m.capabilities.audio} format={yes} />
          <FactRow label="Tools" fact={m.capabilities.tools} format={yes} />
          <FactRow label="Reasoning" fact={m.capabilities.reasoning} format={yes} />
        </dl>
      </Section>
      <Section title="Speed, price and deployment">
        <dl className="facts">
          <FactRow label="Tokens per second" fact={m.speed.tps} format={(v) => fmtNum(v)} />
          <FactRow label="Time to first token" fact={m.speed.ttft_ms} format={(v) => `${fmtNum(v)} ms`} />
          <FactRow label="Latency" fact={m.speed.latency_ms} format={(v) => `${fmtNum(v)} ms`} />
          <FactRow label="Input per 1M tokens" fact={m.pricing.input_per_m} format={fmtUsd} />
          <FactRow label="Output per 1M tokens" fact={m.pricing.output_per_m} format={fmtUsd} />
          <FactRow label="Cached input per 1M" fact={m.pricing.cached_input_per_m} format={fmtUsd} />
          <FactRow label="Batch pricing" fact={m.pricing.batch} />
          <FactRow label="VRAM required" fact={m.deployment.vram_gb} format={(v) => `${fmtNum(v)} GB`} />
          <FactRow label="Inference engines" fact={m.deployment.engines} format={(v) => v.join(", ")} />
        </dl>
      </Section>
      <Section title="Availability and limits">
        <dl className="facts">
          <FactRow label="API" fact={m.availability.api} format={yes} />
          <FactRow label="Downloadable weights" fact={m.availability.weights_url} format={(v) => <External url={v}>Weights</External>} />
          <FactRow label="Licence" fact={m.availability.license} />
          <FactRow label="Changes from the previous version" fact={m.improvements} />
          <FactRow label="Known limitations" fact={m.limitations} />
        </dl>
        <Correct id={m.id} />
      </Section>
      <Section title="Benchmarks" more={{ to: "/ai/benchmarks", label: "Tracker" }}>
        {m.benchmarks.length ? (
          <Scroller label="Benchmark results">
            <table>
              <thead>
                <tr>
                  <th scope="col">Benchmark</th>
                  <th scope="col" className="num">Score</th>
                  <th scope="col">Reported by</th>
                  <th scope="col">Source</th>
                </tr>
              </thead>
              <tbody>
                {m.benchmarks.map((r) => (
                  <tr key={r.id}>
                    <th scope="row">{benchmarkName(r.benchmark_id)}</th>
                    <td className="num">
                      {fmtNum(r.score, 2)} {r.unit}
                    </td>
                    <td>{r.reported_by === "independent" ? "Independent" : "The company"}</td>
                    <td>
                      <External url={r.source_url}>{r.source_name}</External>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroller>
        ) : (
          <Empty>No benchmark results with a source are recorded.</Empty>
        )}
        <Credits items={m.benchmarks.map((r) => r.attribution)} />
      </Section>
      <Section title="Price history">{m.prices.length ? <PriceTable prices={m.prices} /> : <Empty>No prices recorded.</Empty>}</Section>
      <Section title="News about it">
        {m.developments.length ? (
          <div className="ledger">
            {m.developments.map((d) => (
              <DevEntry key={d.id} dev={d} compact />
            ))}
          </div>
        ) : (
          <Empty>No developments mention this model.</Empty>
        )}
      </Section>
    </Page>
  );
}

const CORRECTABLE: [string, string, "text" | "number" | "boolean"][] = [
  ["version", "Version", "text"],
  ["release_date", "Release date (YYYY-MM-DD)", "text"],
  ["architecture", "Architecture", "text"],
  ["params_total_b", "Total parameters (billions)", "number"],
  ["params_active_b", "Active parameters (billions)", "number"],
  ["context_input_tokens", "Maximum input tokens", "number"],
  ["context_output_tokens", "Maximum output tokens", "number"],
  ["open_weights", "Open weights", "boolean"],
  ["license", "Licence", "text"],
  ["vram_gb", "VRAM (GB)", "number"],
  ["limitations", "Known limitations", "text"],
  ["improvements", "Improvements", "text"],
];

/** Owner corrections. A source link is required, so nothing appears without provenance. */
function Correct({ id }: { id: string }) {
  const action = useAction();
  const [field, setField] = useState(CORRECTABLE[0][0]);
  const type = CORRECTABLE.find((c) => c[0] === field)![2];
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const raw = String(data.get("value")).trim();
    const value = type === "number" ? Number(raw) : type === "boolean" ? raw === "true" : raw;
    const ok = await action.run(() => patch(`/intel/models/${id}`, { [field]: value, source_url: String(data.get("source_url")).trim() }), "Fact saved with its source.");
    if (ok) {
      form.reset();
      invalidate("/intel", "/home");
    }
  };
  return (
    <details>
      <summary>Correct or add a fact</summary>
      <form className="form" onSubmit={submit}>
        <Field label="Field">
          <select value={field} onChange={(e) => setField(e.target.value)}>
            {CORRECTABLE.map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Value">
          {type === "boolean" ? (
            <select name="value">
              <option value="true">Yes</option>
              <option value="false">No</option>
            </select>
          ) : (
            <input name="value" type={type} step="any" required />
          )}
        </Field>
        <Field label="Source link" wide>
          <input name="source_url" type="url" required placeholder="https://" />
        </Field>
        <FormError error={action.error} />
        <div className="form-actions">
          <button className="btn" disabled={action.busy}>
            Save fact
          </button>
        </div>
      </form>
    </details>
  );
}
