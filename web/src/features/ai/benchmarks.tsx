// Benchmark tracker: side by side, with company and independent scores, incomparable rows flagged.
import { Fragment, useState, type FormEvent } from "react";
import { post } from "../../lib/api";
import { fmtDay, fmtNum, words } from "../../lib/format";
import { invalidate, useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import { asList, type Benchmark, type BenchmarkResult, type Comparison, type Listish, type ModelSummary, type Page as List, type ResultPage } from "../../lib/types";
import { Credits } from "./credits";
import { Empty, External, Field, FormError, Load, Page, Scroller, Section, Segmented, Select, show, Unknown, useAction } from "../../ui/ui";

const CATEGORY: Record<string, string> = {
  coding: "Coding", math: "Mathematics", reasoning: "Reasoning", knowledge: "General knowledge", agents: "Agents",
  vision: "Vision", long_context: "Long context", instruction: "Instruction following", preference: "Human preference", efficiency: "Efficiency",
};

export function Benchmarks() {
  const [filters, set] = useFilters();
  const chosen = (filters.get("models") ?? "").split(",").filter(Boolean);
  const models = useApi<List<ModelSummary>>("/intel/models", { limit: 200, sort: "newest" });
  const compare = useApi<Comparison>(chosen.length ? "/intel/compare" : null, { models: chosen.join(",") });
  const toggle = (id: string) => set({ models: (chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id]).join(",") || null });

  return (
    <Page title="Benchmarks" meta="Only results with a source link are stored. A dash means no result.">
      <Section title="Compare models">
        <Load q={models} empty={(d) => !d.items.length} emptyView={<Empty>No models recorded yet, so there is nothing to compare.</Empty>}>
          {(d) => (
            <fieldset className="picker">
              <legend>Choose two to five models</legend>
              {d.items.map((m) => (
                <label key={m.id} className="check">
                  <input type="checkbox" checked={chosen.includes(m.id)} disabled={!chosen.includes(m.id) && chosen.length >= 5} onChange={() => toggle(m.id)} />
                  {m.name}
                  <span className="small muted">{m.open_weights === null ? "" : m.open_weights ? "open" : "closed"}</span>
                </label>
              ))}
            </fieldset>
          )}
        </Load>
        {chosen.length > 0 && <Load q={compare}>{(c) => <Matrix c={c} />}</Load>}
      </Section>
      <Results models={models.data?.items ?? []} />
    </Page>
  );
}

function Cell({ r, unit }: { r: BenchmarkResult | null; unit: string }) {
  if (!r)
    return (
      <td className="num">
        <Unknown />
      </td>
    );
  const reasoning = r.config.reasoning;
  return (
    <td className="num">
      {fmtNum(r.score, 2)} {r.unit || unit}
      <small>
        <span className={`by by-${r.reported_by}`}>{r.reported_by === "independent" ? "Independent" : "Company reported"}</span>
      </small>
      {reasoning !== undefined && reasoning !== null && <small>Reasoning: {String(reasoning)}</small>}
      <small>
        <External url={r.source_url}>{r.source_name}</External>
      </small>
      {r.contamination_warning && <small className="warn">Contamination warning: {r.contamination_warning}</small>}
    </td>
  );
}

function Matrix({ c }: { c: Comparison }) {
  if (!c.rows.length && !c.derived.length) return <Empty>No sourced benchmark results exist for these models.</Empty>;
  const categories = [...new Set(c.rows.map((r) => r.benchmark.category))];
  return (
    <>
      {c.warnings.length > 0 && (
        <ul className="caveats" aria-label="Comparison warnings">
          {c.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
      <Scroller label="Benchmark comparison">
        <table className="matrix">
          <thead>
            <tr>
              <th scope="col">Benchmark</th>
              {c.models.map((m) => (
                <th scope="col" key={m.id} className="num">
                  <Link to={`/ai/models/${m.id}`}>{m.name}</Link>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {categories.map((category) => (
              <Fragment key={category}>
                <tr className="group">
                  <th colSpan={c.models.length + 1} scope="colgroup">
                    {CATEGORY[category] ?? words(category)}
                  </th>
                </tr>
                {c.rows
                  .filter((r) => r.benchmark.category === category)
                  .map((row) => (
                    <tr key={row.benchmark.id} className={row.comparable ? undefined : "incomparable"}>
                      <th scope="row">
                        {row.benchmark.name}
                        <small>{row.benchmark.higher_is_better ? "higher is better" : "lower is better"}</small>
                        {!row.comparable && (
                          <small className="warn">
                            <strong>Not comparable.</strong> {row.differences.join("; ")}
                          </small>
                        )}
                        {row.benchmark.contamination_note && <small className="warn">{row.benchmark.contamination_note}</small>}
                      </th>
                      {c.models.map((m) => (
                        <Cell key={m.id} r={row.cells.find((x) => x.model_id === m.id)?.result ?? null} unit={row.benchmark.unit} />
                      ))}
                    </tr>
                  ))}
              </Fragment>
            ))}
            {c.derived.length > 0 && (
              <>
                <tr className="group">
                  <th colSpan={c.models.length + 1} scope="colgroup">
                    Calculated
                  </th>
                </tr>
                {c.derived.map((d) => (
                  <tr key={d.label}>
                    <th scope="row">
                      {d.label}
                      <small className="mono">{d.formula}</small>
                    </th>
                    {d.values.map((v, i) => (
                      <td key={i} className="num">
                        {show(v, (x) => `${fmtNum(x, 3)} ${d.unit}`)}
                      </td>
                    ))}
                  </tr>
                ))}
              </>
            )}
          </tbody>
        </table>
      </Scroller>
      <Credits items={c.attributions} />
    </>
  );
}

/** Score over evaluation date, one dot per result; the table below holds the same numbers. */
function History({ results }: { results: BenchmarkResult[] }) {
  const points = results.filter((r) => r.evaluated_at).sort((a, b) => a.evaluated_at!.localeCompare(b.evaluated_at!));
  if (points.length < 2) return <p className="small muted">A history graph needs at least two dated results.</p>;
  const times = points.map((p) => Date.parse(p.evaluated_at!));
  const [t0, t1] = [times[0], times[times.length - 1]];
  const scores = points.map((p) => p.score);
  const [lo, hi] = [Math.min(...scores), Math.max(...scores)];
  const x = (t: number) => 8 + ((t - t0) / Math.max(1, t1 - t0)) * 584;
  const y = (s: number) => 112 - ((s - lo) / Math.max(1e-9, hi - lo)) * 100;
  return (
    <figure className="history">
      <svg viewBox="0 0 600 120" role="img" aria-label={`Scores from ${fmtNum(lo, 2)} to ${fmtNum(hi, 2)} between ${fmtDay(points[0].evaluated_at!, true)} and ${fmtDay(points[points.length - 1].evaluated_at!, true)}`}>
        {points.map((p, i) => (
          <circle key={p.id} cx={x(times[i])} cy={y(p.score)} r="3.5" className={p.reported_by}>
            <title>{`${p.model_name}: ${p.score} on ${fmtDay(p.evaluated_at!, true)} (${p.reported_by})`}</title>
          </circle>
        ))}
      </svg>
      <figcaption className="small muted">
        {fmtNum(lo, 2)} to {fmtNum(hi, 2)}, {fmtDay(points[0].evaluated_at!, true)} to {fmtDay(points[points.length - 1].evaluated_at!, true)}. Filled dots are independent, hollow are company reported.
      </figcaption>
    </figure>
  );
}

function Results({ models }: { models: ModelSummary[] }) {
  const [filters, set] = useFilters();
  const benchmark = filters.get("benchmark") ?? "";
  const by = filters.get("by") ?? "";
  const benchmarks = useApi<Listish<Benchmark>>("/intel/benchmarks", { limit: 200 });
  const results = useApi<ResultPage>("/intel/benchmarks/results", { benchmark, reported_by: by, limit: 200 });
  const list = asList(benchmarks.data);
  const rows = asList(results.data);
  const openness = new Map(models.map((m) => [m.id, m.open_weights]));
  return (
    <Section title="All recorded results">
      <div className="filters">
        <Select label="Benchmark" value={benchmark} onChange={(v) => set({ benchmark: v })} all="Every benchmark" options={list.map((b): [string, string] => [b.id, `${b.name} (${CATEGORY[b.category] ?? b.category})`])} />
        <Segmented label="Reported by" value={by} onChange={(v) => set({ by: v })} options={[{ value: "", label: "Anyone" }, { value: "independent", label: "Independent" }, { value: "company", label: "Company" }]} />
      </div>
      {benchmark && list.find((b) => b.id === benchmark)?.contamination_note && <p className="caveats">{list.find((b) => b.id === benchmark)!.contamination_note}</p>}
      <Load q={results} empty={() => !rows.length} emptyView={<Empty>No results recorded{benchmark || by ? " for this choice" : ""}. Results need a source link and are never estimated.</Empty>}>
        {() => (
          <>
            {benchmark && (
              <>
                <History results={rows} />
                <Credits items={results.data?.attributions} />
              </>
            )}
            <Scroller label="Recorded results">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Model</th>
                    <th scope="col">Benchmark</th>
                    <th scope="col" className="num">Score</th>
                    <th scope="col">Weights</th>
                    <th scope="col">Reported by</th>
                    <th scope="col">Evaluated</th>
                    <th scope="col">Configuration and source</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <th scope="row">
                        <Link to={`/ai/models/${r.model_id}`}>{r.model_name}</Link>
                      </th>
                      <td>{list.find((b) => b.id === r.benchmark_id)?.name ?? r.benchmark_id}</td>
                      <td className="num">
                        {fmtNum(r.score, 2)} {r.unit}
                      </td>
                      <td>{show(openness.get(r.model_id), (v) => (v ? "Open" : "Proprietary"))}</td>
                      <td>{r.reported_by === "independent" ? "Independent" : "Company"}</td>
                      <td className="mono">{show(r.evaluated_at, (v) => fmtDay(v))}</td>
                      <td>
                        <small>
                          {Object.entries(r.config)
                            .filter(([, v]) => v !== null)
                            .map(([k, v]) => `${words(k)} ${v}`)
                            .join(", ") || "configuration not stated"}
                        </small>
                        <External url={r.source_url}>{r.source_name}</External>
                        {r.contamination_warning && <small className="warn">{r.contamination_warning}</small>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Scroller>
            <Credits items={results.data?.attributions} />
          </>
        )}
      </Load>
      <AddResult benchmarks={list} models={models} />
    </Section>
  );
}

function AddResult({ benchmarks, models }: { benchmarks: Benchmark[]; models: ModelSummary[] }) {
  const action = useAction();
  const [open, setOpen] = useState(false);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const text = (k: string) => String(data.get(k) ?? "").trim();
    const config: Record<string, string> = {};
    for (const key of ["reasoning", "tools", "benchmark_version", "prompt_strategy"]) if (text(key)) config[key] = text(key);
    const ok = await action.run(
      () =>
        post("/intel/benchmarks/results", {
          benchmark_id: text("benchmark_id"),
          model_id: text("model_id"),
          score: Number(text("score")),
          reported_by: text("reported_by"),
          source_url: text("source_url"),
          source_name: text("source_name"),
          evaluated_at: text("evaluated_at") || null,
          config,
        }),
      "Result recorded.",
    );
    if (ok) {
      form.reset();
      invalidate("/intel");
    }
  };
  if (!benchmarks.length || !models.length) return null;
  return (
    <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Record a result you have a source for</summary>
      <form className="form" onSubmit={submit}>
        <Field label="Benchmark">
          <select name="benchmark_id" required>
            {benchmarks.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Model">
          <select name="model_id" required>
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Score">
          <input type="number" step="any" name="score" required />
        </Field>
        <Field label="Reported by">
          <select name="reported_by">
            <option value="independent">Independent evaluator</option>
            <option value="company">The company</option>
          </select>
        </Field>
        <Field label="Source name">
          <input name="source_name" required maxLength={200} />
        </Field>
        <Field label="Source link">
          <input type="url" name="source_url" required />
        </Field>
        <Field label="Evaluated on">
          <input type="date" name="evaluated_at" />
        </Field>
        <Field label="Reasoning">
          <select name="reasoning">
            <option value="">Not stated</option>
            <option value="enabled">Enabled</option>
            <option value="disabled">Disabled</option>
          </select>
        </Field>
        <Field label="Tools">
          <input name="tools" />
        </Field>
        <Field label="Benchmark version">
          <input name="benchmark_version" />
        </Field>
        <FormError error={action.error} />
        <div className="form-actions">
          <button className="btn" disabled={action.busy}>
            Record result
          </button>
        </div>
      </form>
    </details>
  );
}
