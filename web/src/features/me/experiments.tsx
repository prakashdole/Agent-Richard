// Experiments: your own measurements, cost per million tokens with its formula, and comparisons.
import { useState } from "react";
import { del } from "../../lib/api";
import { fmtDay, fmtNum, fmtPct, fmtUsd, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, navigate, useFilters } from "../../lib/router";
import { openCapture } from "../../lib/shell";
import type { Experiment as Item, ExperimentComparison, ExperimentSummary, Page as List } from "../../lib/types";
import { ConfirmButton, Empty, Load, Page, Scroller, Section, show, useAction } from "../../ui/ui";
import { ExperimentForm, refreshPersonal } from "./forms";

type Best = { metric: string; unit: string; higher_is_better: boolean; group: { model_name: string; gpu: string; engine: string }; value: number; runs: number; experiment: ExperimentSummary };

const METRIC: Record<string, string> = {
  aggregate_tps: "Aggregate throughput",
  decode_tps: "Decode speed",
  prefill_tps: "Prefill speed",
  ttft_ms: "Time to first token",
  cost_per_million_tokens: "Cost per 1M tokens",
  memory_used_gb: "Memory used",
};
const metric = (name: string) => METRIC[name] ?? words(name);
/** "Time to first token, cost per 1M tokens": lower-case first letters only, so "1M" survives. */
const bestList = (names: string[]) => names.map((n) => metric(n).replace(/^./, (c) => c.toLowerCase())).join(", ");

export function Experiments() {
  const [filters, set] = useFilters();
  const compare = (filters.get("compare") ?? "").split(",").filter(Boolean);
  const list = useApi<List<ExperimentSummary>>("/experiments", { limit: 200 });
  const bests = useApi<Best[]>("/experiments/bests");
  const toggle = (id: string) => set({ compare: (compare.includes(id) ? compare.filter((x) => x !== id) : [...compare, id]).join(",") || null });

  return (
    <Page
      title="Experiments"
      meta="Every number here was measured by you. Cost per million tokens is calculated from your hourly cost and throughput."
      actions={
        <button type="button" className="btn btn-primary" onClick={() => openCapture("experiment")}>
          Add experiment
        </button>
      }
    >
      {compare.length > 0 && <Comparison ids={compare} onClear={() => set({ compare: null })} />}
      <Load q={list} empty={(d) => !d.items.length} emptyView={<Empty>No experiments yet. Record a run with its GPU, engine, throughput and hourly cost.</Empty>}>
        {(d) => (
          <Scroller label="Experiments">
            <table>
              <thead>
                <tr>
                  <th scope="col">
                    <span className="sr-only">Compare</span>
                  </th>
                  <th scope="col">Experiment</th>
                  <th scope="col">Run</th>
                  <th scope="col">Outcome</th>
                  <th scope="col">GPU and engine</th>
                  <th scope="col" className="num">Tokens/s</th>
                  <th scope="col" className="num">TTFT ms</th>
                  <th scope="col" className="num">Cost per 1M</th>
                </tr>
              </thead>
              <tbody>
                {d.items.map((e) => (
                  <tr key={e.id}>
                    <td>
                      <input type="checkbox" checked={compare.includes(e.id)} onChange={() => toggle(e.id)} aria-label={`Compare ${e.title}`} />
                    </td>
                    <th scope="row">
                      <Link to={`/me/experiments/${e.id}`}>{e.title}</Link>
                      <small>{e.model_name ?? "model not recorded"}</small>
                      {e.personal_bests.length > 0 && <small className="best">Personal best: {bestList(e.personal_bests)}</small>}
                    </th>
                    <td className="mono">{show(e.run_at, (v) => fmtDay(v))}</td>
                    <td>
                      <span className={`outcome o-${e.status}`}>{words(e.status)}</span>
                    </td>
                    <td>
                      {show(e.gpu)} <small>{e.engine}</small>
                    </td>
                    <td className="num">{show(e.aggregate_tps, (v) => fmtNum(v))}</td>
                    <td className="num">{show(e.ttft_ms, (v) => fmtNum(v))}</td>
                    <td className="num">{show(e.cost_per_million_tokens, fmtUsd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroller>
        )}
      </Load>
      <Section title="Personal bests">
        <Load q={bests} empty={(d) => !d.length} emptyView={<Empty>Bests appear once runs share a model, GPU and engine.</Empty>}>
          {(d) => (
            <Scroller label="Personal bests">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Metric</th>
                    <th scope="col">Model, GPU, engine</th>
                    <th scope="col" className="num">Best</th>
                    <th scope="col" className="num">Runs</th>
                    <th scope="col">Set by</th>
                  </tr>
                </thead>
                <tbody>
                  {d.map((b, i) => (
                    <tr key={i}>
                      <th scope="row">{metric(b.metric)}</th>
                      <td>{[b.group.model_name, b.group.gpu, b.group.engine].join(", ")}</td>
                      <td className="num">
                        {b.metric === "cost_per_million_tokens" ? `${fmtUsd(b.value)} per 1M` : `${fmtNum(b.value, 2)} ${b.unit}`}
                      </td>
                      <td className="num">{b.runs}</td>
                      <td>
                        <Link to={`/me/experiments/${b.experiment.id}`}>{b.experiment.title}</Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Scroller>
          )}
        </Load>
      </Section>
    </Page>
  );
}

function Comparison({ ids, onClear }: { ids: string[]; onClear: () => void }) {
  const q = useApi<ExperimentComparison>(ids.length > 1 ? "/experiments/compare" : null, { ids: ids.join(",") });
  return (
    <Section
      title="Comparison"
      actions={
        <button type="button" className="btn btn-quiet" onClick={onClear}>
          Clear
        </button>
      }
    >
      {ids.length < 2 ? (
        <Empty>Tick one more experiment to compare.</Empty>
      ) : (
        <Load q={q}>
          {(c) => (
            <>
              {(c.warnings.length > 0 || !c.comparable) && (
                <ul className="caveats" aria-label="Comparison warnings">
                  {!c.comparable && <li>These runs are not directly comparable.</li>}
                  {c.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              )}
              <Scroller label="Experiment comparison">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Metric</th>
                      {c.experiments.map((e) => (
                        <th scope="col" key={e.id}>
                          <Link to={`/me/experiments/${e.id}`}>{e.title}</Link>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {c.metrics.map((m) => (
                      <tr key={m.name}>
                        <th scope="row">
                          {metric(m.name)} <small>{m.unit}, {m.higher_is_better ? "higher" : "lower"} is better</small>
                        </th>
                        {m.values.map((v, i) => (
                          <td key={i} className={i === m.best_index ? "num is-best" : "num"}>
                            {show(v, (x) => fmtNum(x, 4))}
                            {i === m.best_index && <small>best</small>}
                          </td>
                        ))}
                      </tr>
                    ))}
                    {c.differences.map((d) => (
                      <tr key={d.field} className="differs">
                        <th scope="row">
                          {words(d.field)} <small>differs</small>
                        </th>
                        {d.values.map((v, i) => (
                          <td key={i}>{show(v)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Scroller>
            </>
          )}
        </Load>
      )}
    </Section>
  );
}

export function Experiment({ id }: { id: string }) {
  const q = useApi<Item>(`/experiments/${id}`);
  if (!q.data)
    return (
      <Page title="Experiment">
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  return <Detail e={q.data} />;
}

function Detail({ e }: { e: Item }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();
  const spec = e.spec_decoding;
  const rows: [string, React.ReactNode][] = [
    ["Model", show(e.model_name)],
    ["Version", show(e.model_version)],
    ["GPU", show(e.gpu)],
    ["GPU count", show(e.gpu_count)],
    ["GPU memory", show(e.gpu_memory_gb, (v) => `${fmtNum(v)} GB`)],
    ["Engine", show(e.engine)],
    ["Engine version", show(e.engine_version)],
    ["Quantisation", show(e.quantisation)],
    ["Context length", show(e.context_length, (v) => fmtNum(v, 0))],
    ["Concurrent users", show(e.concurrency)],
    ["Prefill speed", show(e.prefill_tps, (v) => `${fmtNum(v)} tokens/s`)],
    ["Decode speed", show(e.decode_tps, (v) => `${fmtNum(v)} tokens/s`)],
    ["Aggregate throughput", show(e.aggregate_tps, (v) => `${fmtNum(v)} tokens/s`)],
    ["Time to first token", show(e.ttft_ms, (v) => `${fmtNum(v)} ms`)],
    ["Memory used", show(e.memory_used_gb, (v) => `${fmtNum(v)} GB`)],
    ["Speculative decoding", spec ? [spec.method, spec.draft_model && `draft ${spec.draft_model}`, spec.num_speculative_tokens !== null && `${spec.num_speculative_tokens} tokens`, spec.acceptance_rate !== null && `${fmtPct(spec.acceptance_rate)} accepted`].filter(Boolean).join(", ") : "none recorded"],
    ["Hourly cost", show(e.hourly_cost_usd, fmtUsd)],
  ];
  return (
    <Page
      title={e.title}
      meta={[words(e.status), e.run_at && fmtDay(e.run_at, true), e.project?.name].filter(Boolean).join(" · ")}
      actions={
        <>
          <Link className="btn" to={`/me/experiments?compare=${[e.id, e.previous?.id].filter(Boolean).join(",")}`}>
            Compare
          </Link>
          <button type="button" className="btn" aria-expanded={editing} onClick={() => setEditing(!editing)}>
            {editing ? "Close" : "Edit"}
          </button>
          <ConfirmButton
            label="Delete"
            confirm="Delete this experiment?"
            disabled={action.busy}
            onConfirm={() =>
              void action.run(() => del(`/experiments/${e.id}`), "Experiment deleted.").then(() => {
                refreshPersonal();
                navigate("/me/experiments");
              })
            }
          />
        </>
      }
    >
      {editing && <ExperimentForm initial={e} full onDone={() => setEditing(false)} />}
      {e.failure_reason && <p className="error-note">Failed because: {e.failure_reason}</p>}
      {e.personal_bests.length > 0 && <p className="best">Personal best: {bestList(e.personal_bests)}</p>}

      <Section title="Cost per million tokens">
        {e.cost_formula ? (
          <>
            <p className="big-number mono">{show(e.cost_per_million_tokens, fmtUsd)}</p>
            <p className="mono small">{e.cost_formula.formula}</p>
            <dl className="facts">
              {e.cost_formula.steps.map((s) => (
                <div key={s.label}>
                  <dt>{s.label}</dt>
                  <dd className="mono">
                    {show(s.value, (v) => fmtNum(v, 4))} {s.unit}
                  </dd>
                </div>
              ))}
            </dl>
          </>
        ) : (
          <Empty>Unknown. Add both an hourly cost and an aggregate throughput to calculate it.</Empty>
        )}
      </Section>

      <Section title="Setup and results">
        <dl className="facts">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </Section>
      {e.previous && (
        <Section title="Previous run of this setup">
          <p>
            <Link to={`/me/experiments/${e.previous.id}`}>{e.previous.title}</Link>: {show(e.previous.aggregate_tps, (v) => `${fmtNum(v)} tokens/s`)}, {show(e.previous.cost_per_million_tokens, fmtUsd)} per 1M.
          </p>
        </Section>
      )}
      {e.results_text && (
        <Section title="Results">
          <p className="pre">{e.results_text}</p>
        </Section>
      )}
      {e.config_text && (
        <Section title="Configuration">
          <pre className="payload" tabIndex={0}>
            {e.config_text}
          </pre>
        </Section>
      )}
      {e.notes && (
        <Section title="Notes">
          <p className="pre">{e.notes}</p>
        </Section>
      )}
    </Page>
  );
}
