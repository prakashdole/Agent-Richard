// Lenses over the same developments: compute, GitHub, products, industry and social.
import { fmtAgo, fmtCompact, fmtDay, fmtNum, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import { asList, type Listish, type Release, type Repo, type SourceStatus } from "../../lib/types";
import { Empty, External, Load, Page, Scroller, Section, Segmented, Select, show, Unknown } from "../../ui/ui";
import { DevList, TRIAGE_HINT } from "./feed";

export function Compute() {
  const [filters, set] = useFilters();
  const kind = filters.get("kind") || "inference";
  const releases = useApi<Listish<Release>>("/intel/engines");
  return (
    <Page title="GPU and inference" meta="Hardware, engines, kernels, quantisation and serving.">
      <Section title="Engine releases">
        <Load q={releases} empty={(d) => !asList(d).length} emptyView={<Empty>No engine releases collected yet. vLLM, SGLang, llama.cpp, TensorRT-LLM and FlashAttention are followed on refresh.</Empty>}>
          {(d) => (
            <ul className="ledger columns">
              {asList(d)
                .slice(0, 8)
                .map((r) => (
                  <li key={r.id} className="entry">
                    <p className="entry-meta">
                      <Link to={`/ai/github/${r.repo_id}`}>{r.repo_id}</Link>
                      <span>{r.published_at ? fmtDay(r.published_at) : "date unknown"}</span>
                    </p>
                    <h3>
                      <External url={r.url}>{r.name || r.tag}</External>
                    </h3>
                    {r.highlights.length > 0 && (
                      <ul className="lines small">
                        {r.highlights.slice(0, 3).map((h) => (
                          <li key={h}>{h}</li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
            </ul>
          )}
        </Load>
      </Section>
      <Segmented label="Show" value={kind} onChange={(v) => set({ kind: v })} options={[{ value: "inference", label: "Inference and serving" }, { value: "hardware", label: "Hardware" }]} />
      {TRIAGE_HINT}
      <DevList params={{ kind, sort: "newest" }} empty={<Empty>No {kind} developments yet. They arrive with a source refresh.</Empty>} />
      <p>
        <Link to="/ai/pricing">GPU rental and token prices</Link>
      </p>
    </Page>
  );
}

const repoCategories = ["framework", "inference", "mcp", "agent", "sdk", "tool", "research", "model", "other"];

export function GitHub() {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const sort = f("sort") || "growth";
  const q = useApi<Listish<Repo>>("/intel/repos", { sort, category: f("category"), limit: 100 });
  return (
    <Page title="GitHub" meta="Public repository activity. Growth is stars gained in seven days.">
      <div className="filters">
        <Segmented label="Sort" value={sort} onChange={(v) => set({ sort: v })} options={[{ value: "growth", label: "Fastest growing" }, { value: "stars", label: "Most stars" }, { value: "new", label: "Newest" }]} />
        <Select label="Category" value={f("category")} onChange={(category) => set({ category })} all="All" options={repoCategories.map((c): [string, string] => [c, words(c)])} />
      </div>
      <Load q={q} empty={(d) => !asList(d).length} emptyView={<Empty>No repositories collected yet. They arrive from GitHub on refresh; no token is required.</Empty>}>
        {(d) => (
          <Scroller label="Repositories">
            <table>
              <thead>
                <tr>
                  <th scope="col">Repository</th>
                  <th scope="col" className="num">Stars</th>
                  <th scope="col" className="num">7 days</th>
                  <th scope="col">Latest release</th>
                  <th scope="col">Maintenance</th>
                  <th scope="col">Your projects</th>
                </tr>
              </thead>
              <tbody>
                {asList(d).map((r) => (
                  <tr key={r.id}>
                    <th scope="row">
                      <Link to={`/ai/github/${r.id}`}>{r.id}</Link>
                      {r.description && <small>{r.description}</small>}
                    </th>
                    <td className="num">{show(r.stars, fmtCompact)}</td>
                    <td className="num">{show(r.stars_delta_7d, (v) => `${v > 0 ? "+" : ""}${fmtNum(v, 0)}`)}</td>
                    <td>{r.latest_release ? <External url={r.latest_release.url}>{r.latest_release.tag}</External> : <Unknown />}</td>
                    <td>{words(r.maintenance)}</td>
                    <td>
                      {r.related_projects.map((p) => (
                        <Link key={p.id} to={`/me/projects/${p.id}`}>
                          {p.name}{" "}
                        </Link>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroller>
        )}
      </Load>
      <Section title="Repository news">
        <DevList params={{ kind: "repo", sort: "newest" }} empty={<Empty>No repository announcements yet.</Empty>} />
      </Section>
    </Page>
  );
}

export function RepoView({ owner, name }: { owner: string; name: string }) {
  const q = useApi<Repo>(`/intel/repos/${owner}/${name}`);
  const history = useApi<Listish<Release>>("/intel/engines", { repo: `${owner}/${name}`, limit: 50 });
  const releases = asList(history.data).filter((x) => x.repo_id.toLowerCase() === `${owner}/${name}`.toLowerCase());
  const r = q.data;
  if (!r)
    return (
      <Page title={`${owner}/${name}`}>
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  const rows: [string, React.ReactNode][] = [
    ["Stars", show(r.stars, (v) => fmtNum(v, 0))],
    ["Stars in 7 days", show(r.stars_delta_7d, (v) => fmtNum(v, 0))],
    ["Forks", show(r.forks, (v) => fmtNum(v, 0))],
    ["Language", show(r.language)],
    ["Created", show(r.created_at, (v) => fmtDay(v, true))],
    ["Last push", show(r.pushed_at, (v) => fmtAgo(v))],
    ["Maintenance", words(r.maintenance)],
    ["Category", words(r.category)],
  ];
  return (
    <Page title={r.id} meta={r.description ?? undefined} actions={<External url={r.url} className="btn">Open on GitHub</External>}>
      <dl className="facts">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {r.topics.length > 0 && (
        <p className="chips">
          {r.topics.map((t) => (
            <span key={t}>{t}</span>
          ))}
        </p>
      )}
      <Section title="Releases">
        {releases.length ? (
          <ul className="lines">
            {releases.map((x) => (
              <li key={x.id}>
                <span className="mono small muted">{x.published_at ? fmtDay(x.published_at) : "date unknown"}</span> <External url={x.url}>{x.name || x.tag}</External>
              </li>
            ))}
          </ul>
        ) : r.latest_release ? (
          <p>
            Latest: <External url={r.latest_release.url}>{r.latest_release.tag}</External>
          </p>
        ) : (
          <Empty>No releases recorded.</Empty>
        )}
      </Section>
      <Section title="Related to your projects">
        {r.related_projects.length ? (
          <ul className="lines">
            {r.related_projects.map((p) => (
              <li key={p.id}>
                <Link to={`/me/projects/${p.id}`}>{p.name}</Link>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>Not linked to any of your projects.</Empty>
        )}
      </Section>
    </Page>
  );
}

export function Products() {
  return (
    <Page title="Products and developer tools" meta="Launches, plans, limits, deprecations and shutdowns.">
      {TRIAGE_HINT}
      <DevList params={{ kind: "product", sort: "newest" }} empty={<Empty>No product news yet. It arrives with a source refresh.</Empty>} />
    </Page>
  );
}

export function Industry() {
  return (
    <Page title="Industry and business" meta="Funding, acquisitions, people, regulation, grants and credit programmes.">
      {TRIAGE_HINT}
      <DevList params={{ kind: "industry", sort: "newest" }} empty={<Empty>No industry news yet. It arrives with a source refresh.</Empty>} />
    </Page>
  );
}

const PLATFORMS: [string, string][] = [
  ["x", "X"],
  ["reddit", "Reddit"],
  ["hackernews", "Hacker News"],
  ["github", "GitHub"],
  ["huggingface", "Hugging Face"],
  ["blog", "Blogs"],
  ["arxiv", "arXiv"],
  ["openreview", "OpenReview"],
  ["youtube", "YouTube"],
];

const SOCIAL_KINDS = ["real_world_performance", "community_experiment", "viral_demo", "controversy", "criticism", "limitation", "rumour", "leak"];

export function Social() {
  const [filters, set] = useFilters();
  const source = filters.get("source") ?? "";
  const subkind = filters.get("subkind") ?? "";
  const sources = useApi<Listish<SourceStatus>>("/sources");
  const social = asList(sources.data).filter((s) => PLATFORMS.some(([p]) => p === s.platform));
  const off = asList(sources.data).filter((s) => (s.platform === "x" || s.platform === "reddit") && (s.state === "not_configured" || s.state === "disabled" || s.state === "blocked"));
  return (
    <Page title="Social" meta="What people are discussing and building. Rumours are labelled; sentiment is a word-list estimate. Instagram is not used.">
      {off.length > 0 && (
        <ul className="caveats" aria-label="Sources that are not collecting">
          {off.map((s) => (
            <li key={s.id}>
              {s.name}: {s.state === "disabled" ? "Disabled" : s.state === "blocked" ? "Blocked" : "Not configured"}.{s.reason && ` ${s.reason}`} <Link to="/settings#sources">Source settings</Link>
            </li>
          ))}
        </ul>
      )}
      <div className="filters">
        <Select label="Topic of talk" value={subkind} onChange={(v) => set({ subkind: v })} all="Anything" options={SOCIAL_KINDS.map((k): [string, string] => [k, words(k)])} />
        <Select label="Source" value={source} onChange={(v) => set({ source: v })} all="Every platform" options={social.map((s): [string, string] => [s.id, `${s.name} (${PLATFORMS.find(([p]) => p === s.platform)?.[1] ?? s.platform})`])} />
      </div>
      {TRIAGE_HINT}
      <DevList params={{ kind: "social", sort: "newest", source, subkind }} empty={<Empty>No discussions collected yet. Hacker News and public feeds work without keys.</Empty>} />
    </Page>
  );
}
