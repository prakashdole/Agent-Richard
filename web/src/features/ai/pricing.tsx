// Pricing: what things cost, what changed, the cheapest provider and a self-hosting estimate.
import { useState, type FormEvent } from "react";
import { post } from "../../lib/api";
import { fmtDay, fmtNum, fmtUsd, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import { asList, type Listish, type PriceChange, type PricePoint, type SelfHostEstimate } from "../../lib/types";
import { Empty, External, Field, FormError, Load, Page, Scroller, SearchBox, Section, Select, useAction } from "../../ui/ui";
import { DevList } from "./feed";

const UNIT: Record<string, string> = { per_1m_tokens: "per 1M tokens", per_hour: "per hour", per_month: "per month" };
const KINDS = ["input", "output", "cached_input", "batch_input", "batch_output", "gpu_hour", "subscription", "serverless"];
const what = (p: { model_name: string | null; gpu?: string | null }) => p.model_name ?? p.gpu ?? "plan";

export function PriceTable({ prices }: { prices: PricePoint[] }) {
  return (
    <Scroller label="Prices">
      <table>
        <thead>
          <tr>
            <th scope="col">Model or GPU</th>
            <th scope="col">Provider</th>
            <th scope="col">Kind</th>
            <th scope="col" className="num">Price (USD)</th>
            <th scope="col">Observed</th>
            <th scope="col">Source</th>
          </tr>
        </thead>
        <tbody>
          {prices.map((p) => (
            <tr key={p.id}>
              <th scope="row">{p.model_id ? <Link to={`/ai/models/${p.model_id}`}>{what(p)}</Link> : what(p)}</th>
              <td>{p.provider}</td>
              <td>{words(p.kind)}</td>
              <td className="num">
                {fmtUsd(p.price)} <small>{UNIT[p.unit]}</small>
              </td>
              <td className="mono">{fmtDay(p.observed_at)}</td>
              <td>
                <External url={p.source_url}>{p.source_name}</External>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Scroller>
  );
}

export function Pricing() {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const current = useApi<Listish<PricePoint>>("/intel/prices", { model: f("model"), provider: f("provider"), kind: f("kind"), limit: 200 });
  const changes = useApi<Listish<PriceChange>>("/intel/prices/changes", { days: 30 });
  const cheapest = useApi<Listish<PricePoint>>(f("model") ? "/intel/prices/cheapest" : null, { model: f("model") });
  const history = useApi<Listish<PricePoint>>(f("model") ? "/intel/prices/history" : null, { model: f("model"), provider: f("provider") });
  return (
    <Page title="Pricing" meta="Prices are stored with the page they came from and the date they were seen.">
      <Section title="Changes in the last 30 days">
        <Load q={changes} empty={(d) => !asList(d).length} emptyView={<Empty>No price changes observed. A change appears when a later observation differs from an earlier one.</Empty>}>
          {(d) => (
            <Scroller label="Price changes">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Model</th>
                    <th scope="col">Provider and kind</th>
                    <th scope="col" className="num">Was</th>
                    <th scope="col" className="num">Now</th>
                    <th scope="col">Change</th>
                    <th scope="col">Source</th>
                  </tr>
                </thead>
                <tbody>
                  {asList(d).map((c) => (
                    <tr key={`${c.key}-${c.observed_at}`}>
                      <th scope="row">{c.model_name ?? "plan"}</th>
                      <td>
                        {c.provider}, {words(c.kind)}
                      </td>
                      <td className="num">{fmtUsd(c.old_price)}</td>
                      <td className="num">{fmtUsd(c.new_price)}</td>
                      <td>
                        <span className={c.change_pct < 0 ? "drop" : "rise"}>
                          {c.change_pct < 0 ? "Down" : "Up"} {fmtNum(Math.abs(c.change_pct))}%
                        </span>{" "}
                        <span className="mono small muted">{fmtDay(c.observed_at)}</span>
                      </td>
                      <td>
                        <External url={c.source_url}>source</External>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Scroller>
          )}
        </Load>
      </Section>
      <Section title="Current prices">
        <div className="filters">
          <SearchBox label="Model" value={f("model")} onCommit={(model) => set({ model })} />
          <SearchBox label="Provider" value={f("provider")} onCommit={(provider) => set({ provider })} />
          <Select label="Kind" value={f("kind")} onChange={(kind) => set({ kind })} all="Every kind" options={KINDS.map((k): [string, string] => [k, words(k)])} />
        </div>
        {f("model") && cheapest.data && asList(cheapest.data).length > 0 && (
          <p className="observation">
            Cheapest recorded for {f("model")}:{" "}
            {asList(cheapest.data)
              .map((p) => `${words(p.kind).toLowerCase()} ${fmtUsd(p.price)} at ${p.provider}`)
              .join(", ")}
            .
          </p>
        )}
        <Load q={current} empty={(d) => !asList(d).length} emptyView={<Empty>No prices recorded{f("model") || f("provider") || f("kind") ? " for these filters" : " yet"}. Richard does not guess prices.</Empty>}>
          {(d) => <PriceTable prices={asList(d)} />}
        </Load>
      </Section>
      {f("model") && (
        <Section title={`Price history for ${f("model")}`}>
          <Load q={history} empty={(d) => !asList(d).length} emptyView={<Empty>No history for this model.</Empty>}>
            {(d) => <PriceTable prices={[...asList(d)].sort((a, b) => b.observed_at.localeCompare(a.observed_at))} />}
          </Load>
        </Section>
      )}
      <SelfHost />
      <Section title="Offers, credits and plan changes">
        <DevList params={{ kind: "pricing", sort: "newest" }} empty={<Empty>No pricing announcements collected yet. Subscription, free-tier and credit changes appear here.</Empty>} />
      </Section>
    </Page>
  );
}

function SelfHost() {
  const action = useAction();
  const [result, setResult] = useState<SelfHostEstimate | null>(null);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const estimate = await action.run(() =>
      post<SelfHostEstimate>("/intel/selfhost-estimate", { gpu_hourly_usd: Number(data.get("gpu")), aggregate_tps: Number(data.get("tps")), utilisation: Number(data.get("utilisation")) / 100 }),
    );
    if (estimate) setResult(estimate);
  };
  return (
    <Section title="Self-hosting versus API">
      <form className="form" onSubmit={submit}>
        <Field label="GPU cost per hour (USD)">
          <input type="number" name="gpu" min="0.001" step="any" required />
        </Field>
        <Field label="Aggregate tokens per second">
          <input type="number" name="tps" min="0.001" step="any" required />
        </Field>
        <Field label="Busy share of the hour (%)">
          <input type="number" name="utilisation" min="1" max="100" step="any" required defaultValue={50} />
        </Field>
        <FormError error={action.error} />
        <div className="form-actions">
          <button className="btn btn-primary" disabled={action.busy}>
            Estimate
          </button>
        </div>
      </form>
      {result && (
        <div aria-live="polite">
          <p className="big-number mono">{fmtUsd(result.cost_per_1m_usd)}</p>
          <p className="muted small">per 1M tokens, calculated from your three inputs</p>
          <ol className="steps">
            {result.steps.map((s) => (
              <li key={s.label}>
                <span>{s.label}</span>
                <code>{s.formula}</code>
                <span className="mono">
                  {fmtNum(s.value, 4)} {s.unit}
                </span>
              </li>
            ))}
          </ol>
          {result.api_comparison.length > 0 && (
            <ul className="lines">
              {result.api_comparison.map((a) => (
                <li key={`${a.provider}-${a.model_name}`}>
                  <External url={a.source_url}>
                    {a.model_name} at {a.provider}
                  </External>
                  : {fmtUsd(a.blended_per_1m)} per 1M (blended)
                </li>
              ))}
            </ul>
          )}
          <ul className="caveats">
            {result.caveats.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      )}
    </Section>
  );
}
