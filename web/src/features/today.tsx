// Today: the ledger. What happened in AI on the left, what you did on the right,
// and the gutter between them shows which developments touch your work.
import { RefreshCw } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FocusEvent, type PointerEvent, type ReactNode, type RefObject } from "react";
import { fmtAgo, fmtCompact, fmtDateTime, fmtDay, fmtUsd, plural, setServerClock, words } from "../lib/format";
import { useApi } from "../lib/query";
import { useRefresh } from "../lib/refresh";
import { Link } from "../lib/router";
import { openCapture } from "../lib/shell";
import type { Home, PersonalisedItem, DevelopmentSummary } from "../lib/types";
import { Heatmap, Sparkline } from "../ui/charts";
import { DevEntry } from "../ui/dev";
import { Empty, ErrorNote, External, Scroller, Section, show, Skeleton, Tick } from "../ui/ui";

export function Today() {
  const q = useApi<Home>("/home");
  const refresh = useRefresh();
  const home = q.data;
  if (home) setServerClock(home.now, home.timezone);
  useEffect(() => {
    document.title = "Today · Richard";
  }, []);
  // Follow a refresh that was already running when the page opened.
  const serverRefreshing = home?.sources.refreshing;
  const { reload } = q;
  useEffect(() => {
    if (!serverRefreshing) return;
    const timer = setInterval(reload, 3000);
    return () => clearInterval(timer);
  }, [serverRefreshing, reload]);

  if (!home)
    return (
      <div className="page today">
        <header className="masthead">
          <h1>Today</h1>
        </header>
        {q.error ? <ErrorNote error={q.error} onRetry={q.reload} /> : <Skeleton lines={8} />}
      </div>
    );

  return (
    <div className="page today">
      <Masthead home={home} running={refresh.running || !!serverRefreshing} onRefresh={() => void refresh.run()} />
      {q.stale && (
        <div className="stale" role="status">
          This is the last page Richard loaded. The newest update failed: {q.error?.message}{" "}
          <button type="button" className="linkish" onClick={q.reload}>
            Retry
          </button>
        </div>
      )}
      <FirstRun home={home} running={refresh.running} onRefresh={() => void refresh.run()} />
      <Spread home={home} />
      <div className="below">
        <NewModels home={home} />
        <Capabilities home={home} />
        <Papers home={home} />
        <Technologies home={home} />
        <Missed home={home} />
        <Personalised home={home} />
        <Changes home={home} />
        <Watchlist home={home} />
      </div>
    </div>
  );
}

/** "the last 36 hours", "the last 3 days": how far back a first visit's counts reach. */
function reach(from: string, to: string): string {
  const hours = Math.round((Date.parse(to) - Date.parse(from)) / 3_600_000);
  return hours >= 48 && hours % 24 === 0 ? `the last ${hours / 24} days` : `the last ${hours} hours`;
}

function Masthead({ home, running, onRefresh }: { home: Home; running: boolean; onRefresh: () => void }) {
  const { previous_visit_at: since, window_from, first_visit } = home.since;
  const linked = new Set([...home.relevant, ...home.project_changes].map((i) => i.development.id));
  // Each count opens the feed under the server's own rule for "new", so the list has that many.
  const feed = (kind?: string) => `/ai?new_since_visit=1${kind ? `&kind=${kind}` : ""}&sort=newest`;
  const counts: [number, string, string][] = [
    [home.since.count, "development", feed()],
    [home.since.by_kind.model_release ?? 0, "model", feed("model_release")],
    [home.since.by_kind.paper ?? 0, "paper", feed("paper")],
    [home.since.by_kind.pricing ?? 0, "price change", feed("pricing")],
  ];
  // A first visit with nothing collected has no counts worth showing.
  const nothing = first_visit && !home.since.count && !linked.size;
  const span = first_visit ? reach(window_from, home.now) : "";
  const { ok, stale, failing, not_configured, blocked, last_success_at } = home.sources;
  const health = [
    ok ? `${plural(ok, "source")} ok` : "No sources are running",
    failing && `${failing} failing`,
    stale && `${stale} stale`,
    blocked && `${blocked} blocked`,
    not_configured && `${not_configured} need setup`,
  ].filter(Boolean);
  return (
    <header className="masthead">
      <p className="dateline">{fmtDay(home.day, true)}</p>
      <h1>{since ? `Since ${fmtDateTime(since)}` : "Your first visit"}</h1>
      <ul className="counts" hidden={nothing} aria-label={first_visit ? `In ${span}` : "Since your last visit"}>
        {counts.map(([n, noun, to]) => (
          <li key={noun}>
            <Link to={to}>
              <Tick value={n} /> {n === 1 ? noun : `${noun}s`}
            </Link>
          </li>
        ))}
        <li>
          <a href="#your-work">
            <Tick value={linked.size} /> {linked.size === 1 ? "touches" : "touch"} your work
          </a>
        </li>
      </ul>
      {first_visit && !nothing && (
        <p className="counts-note">
          Counts since {fmtDateTime(window_from)}, {span}.
        </p>
      )}
      <p className="health">
        <Link to="/settings#sources">{health.join(", ")}</Link>
        <span>{last_success_at ? `refreshed ${fmtAgo(last_success_at)}` : "never refreshed"}</span>
        <button type="button" className="btn btn-quiet" onClick={onRefresh} disabled={running}>
          <RefreshCw size={14} aria-hidden="true" className={running ? "spinning" : undefined} />
          {running ? "Refreshing…" : "Refresh"}
        </button>
      </p>
    </header>
  );
}

function FirstRun({ home, running, onRefresh }: { home: Home; running: boolean; onRefresh: () => void }) {
  const nothingNew = !home.today.top.length && !home.today.watch.length && !home.new_models.length;
  const nothingMine = !home.recent_activity.items.length;
  if (!nothingNew || !nothingMine || home.workspace === "sample") return null;
  return (
    <div className="first-run">
      <h2>Nothing is recorded yet</h2>
      <p>AI news arrives when sources refresh. Your side fills up as you log activity and import conversations. No account or key is needed to start.</p>
      <div className="row">
        <button type="button" className="btn btn-primary" onClick={onRefresh} disabled={running}>
          Refresh sources
        </button>
        <button type="button" className="btn" onClick={() => openCapture("activity")}>
          Log activity
        </button>
        <button type="button" className="btn" onClick={() => openCapture("conversation")}>
          Paste a conversation
        </button>
        <Link to="/settings#workspace" className="btn btn-quiet">
          Look around the sample workspace
        </Link>
      </div>
    </div>
  );
}

/* ---------- the spread ---------- */

type Node = { route: string; type: string; title: string; links: { dev: string; devTitle: string; reason: string }[] };

function buildSpread(home: Home) {
  const items: PersonalisedItem[] = [...home.project_changes, ...home.relevant];
  const top = home.today.top.slice(0, 6);
  const shown = new Set([...top, ...home.today.watch].map((d) => d.id));
  const extra: DevelopmentSummary[] = [];
  for (const item of items) {
    if (extra.length >= 3 || !item.link || shown.has(item.development.id) || item.kind === "outside_interests") continue;
    shown.add(item.development.id);
    extra.push(item.development);
  }
  const order = [...top, ...extra, ...home.today.watch].map((d) => d.id);
  const nodes = new Map<string, Node>();
  for (const item of items) {
    if (!item.link || !order.includes(item.development.id)) continue;
    const node = nodes.get(item.link.route) ?? { route: item.link.route, type: item.link.type, title: item.link.title, links: [] };
    if (!node.links.some((l) => l.dev === item.development.id)) node.links.push({ dev: item.development.id, devTitle: item.development.title, reason: item.reason });
    nodes.set(item.link.route, node);
  }
  const rank = (n: Node) => Math.min(...n.links.map((l) => order.indexOf(l.dev)));
  // Ordering the right-hand nodes by their first row keeps connectors from crossing.
  return { top, extra, nodes: [...nodes.values()].sort((a, b) => rank(a) - rank(b)).slice(0, 6) };
}

type Active = { dev?: string; node?: string };

function Spread({ home }: { home: Home }) {
  const { top, extra, nodes } = useMemo(() => buildSpread(home), [home]);
  const links = useMemo(() => nodes.flatMap((n) => n.links.map((l) => ({ dev: l.dev, node: n.route }))), [nodes]);
  const [active, setActive] = useState<Active>({});
  const root = useRef<HTMLDivElement>(null);

  const follow = (event: PointerEvent | FocusEvent) => {
    const target = event.target as HTMLElement;
    const dev = target.closest<HTMLElement>("[data-dev]")?.dataset.dev;
    const node = target.closest<HTMLElement>("[data-node]")?.dataset.node;
    if (dev !== active.dev || node !== active.node) setActive({ dev, node });
  };
  const paired = (dev: string) => (active.node ? nodes.find((n) => n.route === active.node)?.links.some((l) => l.dev === dev) : active.dev === dev && links.some((l) => l.dev === dev));

  const matched = [...home.project_changes, ...home.relevant];
  const entry = (dev: DevelopmentSummary) => {
    const connected = nodes.filter((n) => n.links.some((l) => l.dev === dev.id));
    // An unlinked match (a cheaper API, a replacement model) says why right on the entry.
    const match = connected.length ? undefined : matched.find((i) => i.development.id === dev.id && !i.link);
    return (
      <DevEntry
        key={dev.id}
        dev={dev}
        selected={paired(dev.id)}
        reason={match && `${PERSONAL.find(([k]) => k === match.kind)?.[1]}. ${match.reason}`}
        extra={
          connected.length > 0 && (
            <ul className="connects">
              {connected.map((n) => (
                <li key={n.route}>
                  Connects to <Link to={n.route}>{n.title}</Link>. {n.links.find((l) => l.dev === dev.id)?.reason}
                </li>
              ))}
            </ul>
          )
        }
      />
    );
  };
  const open = home.recent_activity.items.filter((a) => a.state === "open");

  return (
    <div className="spread" ref={root} onPointerOver={follow} onFocus={follow} onPointerLeave={() => setActive({})}>
      <section className="spread-ai" aria-labelledby="in-ai">
        <header className="section-head">
          <h2 id="in-ai">In AI</h2>
          <Link to="/ai" className="more">
            Whole feed
          </Link>
        </header>
        {top.length === 0 && (
          <Empty>
            {home.today.watch.length
              ? "Nothing well sourced today. What there is sits under Watch, below."
              : "No developments today. They appear after a source refresh, or when you save a link to the AI feed."}
          </Empty>
        )}
        <div className="ledger">
          {top.map(entry)}
          {extra.length > 0 && <h3 className="sub">Also touching your work</h3>}
          {extra.map(entry)}
        </div>
        {home.today.watch.length > 0 && (
          <div className="watch">
            <h3 className="sub">Watch: notable, weakly sourced</h3>
            <div className="ledger">
              {home.today.watch.slice(0, 4).map((d) => (
                <DevEntry key={d.id} dev={d} compact actions={false} />
              ))}
            </div>
          </div>
        )}
      </section>

      <div className="gutter" aria-hidden="true" />

      <section className="spread-me" id="your-work" aria-labelledby="in-work">
        <header className="section-head">
          <h2 id="in-work">In your work</h2>
          <Link to="/me" className="more">
            Your record
          </Link>
        </header>

        {nodes.length > 0 && (
          <ul className="nodes" aria-label="Your work that today's developments connect to">
            {nodes.map((n) => {
              const current = n.links.find((l) => l.dev === active.dev) ?? n.links[0];
              const on = active.node === n.route || n.links.some((l) => l.dev === active.dev);
              return (
                <li key={n.route} data-node={n.route} data-selected={on || undefined}>
                  <p className="entry-meta">
                    <span>{words(n.type)}</span>
                    <span>{plural(n.links.length, "development")}</span>
                  </p>
                  <h3>
                    <Link to={n.route}>{n.title}</Link>
                  </h3>
                  <p className="node-reason">{current.reason}</p>
                  <span className="sr-only">Linked to: {n.links.map((l) => l.devTitle).join("; ")}</span>
                </li>
              );
            })}
          </ul>
        )}

        <div className="progress">
          <p className="observation">{home.progress?.observation || "Your progress appears once you log work or import a conversation."}</p>
          {home.progress && (
            <p className="small muted">
              <Link to="/me/knowledge">
                {home.progress.demonstrated.count} of {home.progress.demonstrated.of} concepts demonstrated
              </Link>
              {home.progress.concepts_needing_attention > 0 && (
                <>
                  {" · "}
                  <Link to="/me/gaps">{home.progress.concepts_needing_attention} need attention</Link>
                </>
              )}
            </p>
          )}
        </div>

        <Link to="/me" className="heat-link">
          <Heatmap days={home.recent_activity.heatmap} to={home.day} weeks={18} />
          <span className="small muted">
            Last 18 weeks<span className="sr-only">: open your activity year</span>
          </span>
        </Link>

        {home.progress && (home.progress.open_problems > 0 || home.progress.unfinished > 0) && (
          <div>
            <h3 className="sub">
              <Link to="/me/activity?kind=problem">{plural(home.progress.open_problems, "open problem")}</Link>
              {", "}
              <Link to="/me/activity?kind=unfinished">{home.progress.unfinished} unfinished</Link>
            </h3>
            {open.length > 0 && (
              <ul className="lines">
                {open.slice(0, 4).map((a) => (
                  <li key={a.id}>
                    <span className="mono small muted">{words(a.kind)}</span> {a.title}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div>
          <h3 className="sub">Recent activity</h3>
          {home.recent_activity.items.length ? (
            <ul className="lines">
              {home.recent_activity.items.slice(0, 5).map((a) => (
                <li key={a.id}>
                  <span className="mono small muted">{fmtDay(a.day)}</span> {a.title}
                </li>
              ))}
            </ul>
          ) : (
            <Empty
              action={
                <button type="button" className="btn" onClick={() => openCapture("activity")}>
                  Log activity
                </button>
              }
            >
              Nothing logged yet. Press n to record what you worked on.
            </Empty>
          )}
        </div>
      </section>
      <Connectors root={root} links={links} active={active} />
    </div>
  );
}

const DRAWN = "richard.drawn";
function drawnLinks(): Set<string> {
  try {
    return new Set(JSON.parse(sessionStorage.getItem(DRAWN) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

/** Hairlines measured from the rendered rows, redrawn when the layout changes. */
function Connectors({ root, links, active }: { root: RefObject<HTMLDivElement | null>; links: { dev: string; node: string }[]; active: Active }) {
  const [paths, setPaths] = useState<{ key: string; dev: string; node: string; d: string }[]>([]);
  const [drawnBefore] = useState(drawnLinks);

  // A plain effect: the parent's ref is not attached yet during a child's layout effect.
  useEffect(() => {
    const container = root.current;
    if (!container) return;
    const measure = () => {
      const box = container.getBoundingClientRect();
      const edge = container.querySelector(".spread-ai")?.getBoundingClientRect().right ?? 0;
      setPaths(
        links.flatMap(({ dev, node }) => {
          const from = container.querySelector(`[data-dev="${CSS.escape(dev)}"] h3`)?.getBoundingClientRect();
          const to = container.querySelector(`[data-node="${CSS.escape(node)}"] h3`)?.getBoundingClientRect();
          const nodeBox = container.querySelector(`[data-node="${CSS.escape(node)}"]`)?.getBoundingClientRect();
          if (!from || !to || !nodeBox) return [];
          const [x1, y1, x2, y2] = [edge - box.left, from.top + 12 - box.top, nodeBox.left - box.left, to.top + to.height / 2 - box.top];
          const mid = (x1 + x2) / 2;
          return [{ key: `${dev} ${node}`, dev, node, d: `M${x1} ${y1}C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}` }];
        }),
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(container);
    void document.fonts?.ready.then(measure);
    return () => observer.disconnect();
  }, [root, links]);

  useEffect(() => {
    if (!paths.length) return;
    try {
      sessionStorage.setItem(DRAWN, JSON.stringify([...new Set([...drawnLinks(), ...paths.map((p) => p.key)])]));
    } catch {
      /* storage blocked: connectors draw again next time */
    }
  }, [paths]);

  return (
    <svg className="connectors" aria-hidden="true">
      {paths.map((p) => (
        <path key={p.key} d={p.d} pathLength={1} className={drawnBefore.has(p.key) ? undefined : "draw"} data-on={(active.node ? active.node === p.node : active.dev === p.dev) || undefined} />
      ))}
    </svg>
  );
}

/* ---------- the rest of the page ---------- */

function Wide({ children }: { children: ReactNode }) {
  return <div className="below-wide">{children}</div>;
}

function NewModels({ home }: { home: Home }) {
  return (
    <Wide>
      <Section title="New models" more={{ to: "/ai/models", label: "All models" }}>
        {home.new_models.length ? (
          <Scroller label="New models">
            <table>
              <thead>
                <tr>
                  <th scope="col">Model</th>
                  <th scope="col" className="wide-only">Developer</th>
                  <th scope="col" className="wide-only">Released</th>
                  <th scope="col" className="num">Context</th>
                  <th scope="col" className="num">In / out per 1M</th>
                  <th scope="col">Weights</th>
                </tr>
              </thead>
              <tbody>
                {home.new_models.slice(0, 6).map((m) => (
                  <tr key={m.id}>
                    <th scope="row">
                      <Link to={`/ai/models/${m.id}`}>
                        {m.name}
                      </Link>
                      <small className="narrow-only">{m.developer}</small>
                    </th>
                    <td className="wide-only">{show(m.developer)}</td>
                    <td className="mono wide-only">{show(m.release_date, (d) => fmtDay(d))}</td>
                    <td className="num">{show(m.context_input_tokens, fmtCompact)}</td>
                    <td className="num">
                      {show(m.input_per_m, fmtUsd)} / {show(m.output_per_m, fmtUsd)}
                    </td>
                    <td>{show(m.open_weights, (v) => (v ? "Open" : "Closed"))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroller>
        ) : (
          <Empty>No new models. They are collected from releases and announcements when sources refresh.</Empty>
        )}
      </Section>
    </Wide>
  );
}

function Capabilities({ home }: { home: Home }) {
  return (
    <Wide>
      <Section title="Extraordinary capabilities" more={{ to: "/ai/capabilities", label: "All demonstrations" }}>
        {home.capabilities.length ? (
          <ul className="ledger columns">
            {home.capabilities.slice(0, 4).map((c) => (
              <li key={c.id} className="entry">
                <p className="entry-meta">
                  <span>{c.category && words(c.category)}</span>
                  <span>{c.model ?? "model unknown"}</span>
                </p>
                <h3>{c.development_id ? <Link to={`/ai/d/${c.development_id}`}>{c.title}</Link> : <Link to="/ai/capabilities">{c.title}</Link>}</h3>
                {c.what_happened && <p className="entry-summary">{c.what_happened}</p>}
                <p className="entry-foot small">
                  <span>Credibility: {c.credibility}</span>
                  <span>Reproduced: {c.reproduced}</span>
                </p>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No demonstrations yet. They appear when a source reports a new capability.</Empty>
        )}
      </Section>
    </Wide>
  );
}

function Papers({ home }: { home: Home }) {
  return (
    <Section title="Trending research" more={{ to: "/ai/papers", label: "All papers" }}>
      {home.trending.papers.length ? (
        <ul className="ledger">
          {home.trending.papers.slice(0, 4).map((p) => (
            <li key={p.id} className="entry">
              <h3>
                <Link to={`/ai/papers/${p.id}`}>{p.title}</Link>
              </h3>
              <p className="entry-meta">
                <span>{p.labs[0] ?? p.authors[0] ?? "authors unknown"}</span>
                {p.trending.hf_upvotes !== null && <span>{p.trending.hf_upvotes} upvotes</span>}
                {p.trending.hn_points !== null && <span>{p.trending.hn_points} HN points</span>}
                {p.code_url && <External url={p.code_url}>Code</External>}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>No trending papers. arXiv and community signals arrive with a refresh.</Empty>
      )}
    </Section>
  );
}

function Technologies({ home }: { home: Home }) {
  return (
    <Section title="Technology radar" more={{ to: "/ai/radar", label: "Full radar" }}>
      {home.trending.technologies.length ? (
        <ul className="ledger">
          {home.trending.technologies.slice(0, 5).map((t) => (
            <li key={t.id} className="entry tech-row">
              <h3>
                <Link to={`/ai/radar/${t.id}`}>{t.name}</Link>
              </h3>
              <span className="small">{words(t.trend)}</span>
              <Sparkline values={t.series.map((s) => s.papers + s.discussions + s.repos)} label={`${t.name}, weekly signals`} />
            </li>
          ))}
        </ul>
      ) : (
        <Empty>No tracked technologies have weekly signals yet.</Empty>
      )}
    </Section>
  );
}

function Missed({ home }: { home: Home }) {
  return (
    <Wide>
      <Section title="What you missed" more={{ to: "/briefing/week", label: "Weekly briefing" }}>
        {home.missed.length ? (
          <table className="missed">
            <thead>
              <tr>
                <th scope="col">Development</th>
                <th scope="col">Your status</th>
              </tr>
            </thead>
            <tbody>
              {home.missed.slice(0, 6).map((m) => (
                <tr key={m.development.id}>
                  <th scope="row">
                    <Link to={`/ai/d/${m.development.id}`}>{m.development.title}</Link>
                    <small>{m.reason}</small>
                  </th>
                  <td>
                    <span className={`status status-${m.your_status}`}>{m.status_label}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <Empty>Nothing to report. This compares important developments with what you have logged and opened.</Empty>
        )}
      </Section>
    </Wide>
  );
}

const PERSONAL: [PersonalisedItem["kind"], string][] = [
  ["replacement_model", "Could replace a model you use"],
  ["cheaper_api", "Cheaper than what you pay"],
  ["better_infrastructure", "Better infrastructure"],
  ["related_problem", "Related to a problem you hit"],
  ["relevant_to_experiment", "Relevant to your experiments"],
  ["answers_question", "May answer an open question"],
  ["affects_startup", "Affects your startup"],
  ["affects_project", "Affects a project"],
  ["outside_interests", "Outside your usual interests"],
];

/** Everything matched to you that the spread above does not already show. */
function Personalised({ home }: { home: Home }) {
  const { top, extra } = buildSpread(home);
  const shown = new Set([...top, ...extra, ...home.today.watch].map((d) => d.id));
  const rest = home.relevant.filter((i) => !shown.has(i.development.id));
  if (!rest.length) return null;
  return (
    <Wide>
      <Section title="Also relevant to you">
        <ul className="ledger columns">
          {PERSONAL.flatMap(([kind, label]) =>
            rest
              .filter((i) => i.kind === kind)
              .slice(0, 3)
              .map((i) => (
                <li key={`${kind}-${i.development.id}`} className="entry">
                  <p className="entry-meta">
                    <span>{label}</span>
                    {i.link && <Link to={i.link.route}>{i.link.title}</Link>}
                  </p>
                  <h3>
                    <Link to={`/ai/d/${i.development.id}`}>{i.development.title}</Link>
                  </h3>
                  <p className="entry-why">{i.reason}</p>
                </li>
              )),
          )}
        </ul>
      </Section>
    </Wide>
  );
}

function Changes({ home }: { home: Home }) {
  return (
    <>
      <Section title="Changes affecting your projects" more={{ to: "/me/projects", label: "Projects" }}>
        {home.project_changes.length ? (
          <ul className="ledger">
            {home.project_changes.slice(0, 5).map((c) => (
              <li key={`${c.development.id}-${c.link?.id}`} className="entry">
                <p className="entry-meta">
                  {c.link ? <Link to={c.link.route}>{c.link.title}</Link> : <span>Your work</span>}
                  <span>{words(c.kind)}</span>
                </p>
                <h3>
                  <Link to={`/ai/d/${c.development.id}`}>{c.development.title}</Link>
                </h3>
                <p className="entry-why">{c.reason}</p>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>Nothing affects your projects right now. Add a project with its technologies to see changes here.</Empty>
        )}
      </Section>
      <Section title="Gone out of date">
        {home.freshness.length ? (
          <ul className="ledger">
            {home.freshness.slice(0, 5).map((f) => (
              <li key={f.id} className="entry">
                <p className="entry-meta">
                  <Link to={f.your_context.route}>{f.your_context.title}</Link>
                  <time dateTime={f.detected_at}>{fmtAgo(f.detected_at)}</time>
                </p>
                <h3>{f.development ? <Link to={`/ai/d/${f.development.id}`}>{f.title}</Link> : f.title}</h3>
                <p className="entry-why">{f.detail}</p>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>Nothing you looked at earlier has changed.</Empty>
        )}
      </Section>
    </>
  );
}

function Watchlist({ home }: { home: Home }) {
  const names = home.watchlist.watchlists.map((w) => w.name);
  return (
    <Wide>
      <Section title="Your watchlist" more={{ to: "/ai/watchlists", label: "Manage watchlists" }}>
        {names.length > 0 && <p className="small muted">{names.join(", ")}</p>}
        {home.watchlist.entries.length ? (
          <ol className="timeline">
            {home.watchlist.entries.slice(0, 8).map((e, i) => (
              <li key={`${e.at}-${i}`}>
                <time className="mono" dateTime={e.at}>
                  {fmtDay(e.at)}
                </time>
                <span className="mono small muted">{e.company}</span>
                <span>{e.development_id ? <Link to={`/ai/d/${e.development_id}`}>{e.title}</Link> : <External url={e.url}>{e.title}</External>}</span>
                <span className="small muted">{words(e.kind)}</span>
              </li>
            ))}
          </ol>
        ) : (
          <Empty
            action={
              <Link to="/ai/watchlists" className="btn">
                {names.length ? "Edit watchlists" : "Create a watchlist"}
              </Link>
            }
          >
            {names.length ? "No activity from watched companies yet." : "You are not watching anyone. A watchlist follows companies, topics or models."}
          </Empty>
        )}
      </Section>
    </Wide>
  );
}
