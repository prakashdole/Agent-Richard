// Papers: newly published and discussed, each with a short intelligence report.
import { fmtDay, plural, words } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link, useFilters } from "../../lib/router";
import type { Page as List, Paper } from "../../lib/types";
import { Empty, External, Load, Page, SearchBox, Section, Segmented, show } from "../../ui/ui";

function Signals({ p }: { p: Paper }) {
  return (
    <>
      {p.trending.hf_upvotes !== null && <span>{p.trending.hf_upvotes} upvotes</span>}
      {p.trending.hn_points !== null && <span>{p.trending.hn_points} HN points</span>}
      {p.trending.discussions > 0 && <span>{plural(p.trending.discussions, "discussion")}</span>}
    </>
  );
}

export function PaperRow({ p }: { p: Paper }) {
  return (
    <li className="entry">
      <p className="entry-meta">
        <span>{p.published_at ? fmtDay(p.published_at) : "date unknown"}</span>
        {p.labs.length > 0 && <span>{p.labs.join(", ")}</span>}
        <Signals p={p} />
      </p>
      <h3>
        <Link to={`/ai/papers/${p.id}`}>{p.title}</Link>
      </h3>
      {p.report.main_finding && <p className="entry-summary">{p.report.main_finding}</p>}
      <p className="row small">
        {p.code_url && <External url={p.code_url}>Code</External>}
        {p.weights_url && <External url={p.weights_url}>Weights</External>}
        {p.tags.slice(0, 4).map((t) => (
          <span key={t} className="muted">
            {words(t)}
          </span>
        ))}
      </p>
    </li>
  );
}

export function Papers() {
  const [filters, set] = useFilters();
  const f = (k: string) => filters.get(k) ?? "";
  const q = useApi<List<Paper>>("/intel/papers", { q: f("q"), sort: f("sort") || "newest", limit: 100, cursor: f("cursor") });
  const has = f("has");
  const shown = (q.data?.items ?? []).filter((p) => (has === "code" ? p.code_url : has === "weights" ? p.weights_url : true));
  return (
    <Page title="Research papers">
      <div className="filters">
        <Segmented label="Sort" value={f("sort") || "newest"} onChange={(sort) => set({ sort, cursor: null })} options={[{ value: "newest", label: "Newest" }, { value: "relevance", label: "For you" }, { value: "importance", label: "Most discussed" }]} />
        <Segmented label="Released with" value={f("has")} onChange={(has) => set({ has })} options={[{ value: "", label: "Anything" }, { value: "code", label: "Code" }, { value: "weights", label: "Weights" }]} />
        <SearchBox label="Text" value={f("q")} onCommit={(v) => set({ q: v, cursor: null })} />
      </div>
      <Load q={q} empty={() => !shown.length} emptyView={<Empty>{f("q") || f("has") ? "No paper matches these filters." : "No papers yet. They are collected from arXiv and research feeds on refresh."}</Empty>}>
        {(d) => (
          <>
            <ul className="ledger">
              {shown.map((p) => (
                <PaperRow key={p.id} p={p} />
              ))}
            </ul>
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

const METHOD: Record<string, string> = {
  abstract_extract: "Sentences pulled from the abstract by local rules. Nothing was rewritten.",
  fireworks: "Written by the external model you enabled. Check it against the paper.",
  owner: "Written by you.",
};

export function PaperView({ id }: { id: string }) {
  const q = useApi<Paper>(`/intel/papers/${id}`);
  const p = q.data;
  if (!p)
    return (
      <Page title="Paper">
        <Load q={q}>{() => null}</Load>
      </Page>
    );
  const report: [string, string | null][] = [
    ["What changed", p.report.what_changed],
    ["Main finding", p.report.main_finding],
    ["Evidence", p.report.evidence],
    ["Limitations", p.report.limitations],
    ["Significance", p.report.significance],
  ];
  return (
    <Page title={p.title} meta={[p.authors.slice(0, 8).join(", ") + (p.authors.length > 8 ? ` and ${p.authors.length - 8} more` : ""), p.published_at && fmtDay(p.published_at, true), p.arxiv_id && `arXiv ${p.arxiv_id}`].filter(Boolean).join(" · ")} narrow>
      <p className="row">
        <External url={p.url}>Paper</External>
        {p.pdf_url && <External url={p.pdf_url}>PDF</External>}
        {p.code_url ? <External url={p.code_url}>Code</External> : <span className="muted">No code found</span>}
        {p.weights_url ? <External url={p.weights_url}>Weights</External> : <span className="muted">No weights found</span>}
        {p.development_id && <Link to={`/ai/d/${p.development_id}`}>Coverage and evidence</Link>}
      </p>
      <p className="entry-meta">
        <span>{p.labs.join(", ") || "lab unknown"}</span>
        <Signals p={p} />
      </p>
      <Section title="Report">
        <dl className="facts facts-stacked">
          {report.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{show(value)}</dd>
            </div>
          ))}
        </dl>
        <p className="small muted">{p.report.method ? METHOD[p.report.method] : "No report has been produced for this paper."}</p>
      </Section>
      {p.concepts.length > 0 && (
        <Section title="Connects to your knowledge">
          <p className="chips">
            {p.concepts.map((c) => (
              <Link key={c.slug} to={`/me/knowledge/${c.slug}`}>
                {c.name}
              </Link>
            ))}
          </p>
        </Section>
      )}
    </Page>
  );
}
