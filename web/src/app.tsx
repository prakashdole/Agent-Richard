import { BrainCircuit, LayoutDashboard, Moon, Plus, Search, Settings as SettingsIcon, Sun, SunMoon, UserRound } from "lucide-react";
import { useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
import { nextTheme, setTheme, setWorkspace, themeLabel, useTheme, useWorkspace } from "./lib/prefs";
import { setTimezone } from "./lib/format";
import { clearCache, useApi } from "./lib/query";
import { useVisit } from "./lib/visit";
import type { Settings as SettingsData } from "./lib/types";
import { Link, matchPath, useLocation, useScrollMemory } from "./lib/router";
import { AI_LENSES, ME_LENSES, openCapture, openPalette, useShell } from "./lib/shell";
import { AlertsButton } from "./features/alerts";
import { Capture } from "./features/capture";
import { Palette } from "./features/palette";
import { Today } from "./features/today";
import { Activity } from "./features/me/activity";
import { AiUse } from "./features/me/ai-use";
import { Analytics } from "./features/me/analytics";
import { Conversation, Conversations } from "./features/me/conversations";
import { Experiment, Experiments } from "./features/me/experiments";
import { Gaps } from "./features/me/gaps";
import { Import } from "./features/me/import";
import { Concept, Knowledge } from "./features/me/knowledge";
import { Library } from "./features/me/library";
import { Overview } from "./features/me/overview";
import { ProjectView, Projects } from "./features/me/projects";
import { Benchmarks } from "./features/ai/benchmarks";
import { Capabilities } from "./features/ai/capabilities";
import { Development } from "./features/ai/detail";
import { Feed } from "./features/ai/feed";
import { Compute, GitHub, Industry, Products, RepoView, Social } from "./features/ai/lenses";
import { ModelView, Models } from "./features/ai/models";
import { PaperView, Papers } from "./features/ai/papers";
import { Pricing } from "./features/ai/pricing";
import { Radar, TechnologyView } from "./features/ai/radar";
import { CompanyView, Watchlists } from "./features/ai/watchlists";
import { Briefing } from "./features/briefing";
import { Settings } from "./features/settings";
import { Page, Skeleton, Toaster } from "./ui/ui";

type Params = Record<string, string>;
// Order matters: literal paths come before their ":id" siblings.
const ROUTES: [string, (p: Params) => ReactNode][] = [
  ["/", () => <Today />],
  ["/me", () => <Overview />],
  ["/me/activity", () => <Activity />],
  ["/me/conversations", () => <Conversations />],
  ["/me/conversations/:id", (p) => <Conversation id={p.id} />],
  ["/me/import", () => <Import />],
  ["/me/knowledge", () => <Knowledge />],
  ["/me/knowledge/:slug", (p) => <Concept slug={p.slug} />],
  ["/me/gaps", () => <Gaps />],
  ["/me/ai-use", () => <AiUse />],
  ["/me/projects", () => <Projects />],
  ["/me/projects/:id", (p) => <ProjectView id={p.id} />],
  ["/me/experiments", () => <Experiments />],
  ["/me/experiments/:id", (p) => <Experiment id={p.id} />],
  ["/me/library", () => <Library />],
  ["/me/analytics", () => <Analytics />],
  ["/ai", () => <Feed />],
  ["/ai/d/:id", (p) => <Development id={p.id} />],
  ["/ai/models", () => <Models />],
  ["/ai/models/:id", (p) => <ModelView id={p.id} />],
  ["/ai/capabilities", () => <Capabilities />],
  ["/ai/papers", () => <Papers />],
  ["/ai/papers/:id", (p) => <PaperView id={p.id} />],
  ["/ai/radar", () => <Radar />],
  ["/ai/radar/:id", (p) => <TechnologyView id={p.id} />],
  ["/ai/benchmarks", () => <Benchmarks />],
  ["/ai/compute", () => <Compute />],
  ["/ai/github", () => <GitHub />],
  ["/ai/github/:owner/:name", (p) => <RepoView owner={p.owner} name={p.name} />],
  ["/ai/products", () => <Products />],
  ["/ai/industry", () => <Industry />],
  ["/ai/pricing", () => <Pricing />],
  ["/ai/social", () => <Social />],
  ["/ai/watchlists", () => <Watchlists />],
  ["/ai/companies/:id", (p) => <CompanyView id={p.id} />],
  ["/settings", () => <Settings />],
  ["/briefing/:period", (p) => <Briefing period={p.period} />],
];

function resolve(path: string): ReactNode {
  for (const [pattern, view] of ROUTES) {
    const params = matchPath(pattern, path);
    // Keyed by path so switching between two records never reuses form state.
    if (params) return <div key={path}>{view(params)}</div>;
  }
  return (
    <Page title="No such page">
      <p>
        Nothing lives at this address. <Link to="/">Go to Today</Link> or press <kbd>/</kbd> to search.
      </p>
    </Page>
  );
}

const isTyping = (el: EventTarget | null) => el instanceof HTMLElement && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

function useOnline() {
  return useSyncExternalStore(
    (f) => {
      window.addEventListener("online", f);
      window.addEventListener("offline", f);
      return () => {
        window.removeEventListener("online", f);
        window.removeEventListener("offline", f);
      };
    },
    () => navigator.onLine,
  );
}

function LensRow({ items, path, label }: { items: [string, string][]; path: string; label: string }) {
  const [row, setRow] = useState<HTMLElement | null>(null);
  useEffect(() => {
    // Keep the current lens visible on narrow screens without moving the page.
    const current = row?.querySelector<HTMLElement>('[aria-current="page"]');
    if (row && current) row.scrollLeft = current.offsetLeft - row.clientWidth / 2 + current.clientWidth / 2;
  }, [row, path]);
  const active = (to: string) => (to === "/ai" ? path === "/ai" || path.startsWith("/ai/d/") : to === "/me" ? path === "/me" : path === to || path.startsWith(`${to}/`) || (to === "/ai/watchlists" && path.startsWith("/ai/companies/")) || (to === "/me/conversations" && path === "/me/import"));
  return (
    <nav className="lenses" aria-label={label} ref={setRow}>
      {items.map(([to, text]) => (
        <Link key={to} to={to} aria-current={active(to) ? "page" : undefined}>
          {text}
        </Link>
      ))}
    </nav>
  );
}

export function App() {
  const loc = useLocation();
  const workspace = useWorkspace();
  const theme = useTheme();
  const online = useOnline();
  const shell = useShell();
  useScrollMemory(loc);
  const visited = useVisit();
  // A deep link must show days in the owner's timezone even before Today has been opened.
  const settings = useApi<SettingsData>("/settings");
  if (settings.data) setTimezone(settings.data.timezone);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openPalette();
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey || isTyping(event.target) || document.querySelector("dialog[open]")) return;
      if (event.key === "/") openPalette();
      else if (event.key === "n") openCapture();
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const path = loc.path.replace(/(.)\/+$/, "$1");
  const area = path === "/" ? "today" : path.startsWith("/me") ? "me" : path.startsWith("/ai") ? "ai" : "";
  const ThemeIcon = theme === "light" ? Sun : theme === "dark" ? Moon : SunMoon;
  const primary = (
    <>
      <Link to="/" aria-current={area === "today" ? "page" : undefined}><LayoutDashboard size={15} aria-hidden="true" />Today</Link>
      <Link to="/me" aria-current={area === "me" ? "page" : undefined}><UserRound size={15} aria-hidden="true" />Me</Link>
      <Link to="/ai" aria-current={area === "ai" ? "page" : undefined}><BrainCircuit size={15} aria-hidden="true" />AI</Link>
    </>
  );

  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <Link to="/" className="wordmark">
          Richard
        </Link>
        <nav className="primary" aria-label="Primary">
          {primary}
        </nav>
        <span className="grow" />
        {workspace === "sample" && <span className="sample-badge">Sample</span>}
        <button type="button" className="search-btn" onClick={openPalette} title="Search (⌘K or /)" aria-keyshortcuts="Meta+K Control+K /">
          <Search size={16} aria-hidden="true" />
          <span>Search</span>
          <kbd aria-hidden="true">⌘K</kbd>
        </button>
        <button type="button" className="btn btn-primary capture-btn" onClick={() => openCapture()} title="Capture (n)" aria-keyshortcuts="n">
          <Plus size={16} aria-hidden="true" />
          <span>Capture</span>
          <kbd aria-hidden="true">n</kbd>
        </button>
        <AlertsButton />
        <button type="button" className="icon-btn theme-btn" aria-label={themeLabel[theme]} title={themeLabel[theme]} onClick={() => setTheme(nextTheme(theme))}>
          <ThemeIcon size={18} aria-hidden="true" />
        </button>
        <Link to="/settings" className="icon-btn" aria-label="Settings" aria-current={path === "/settings" ? "page" : undefined}>
          <SettingsIcon size={18} aria-hidden="true" />
        </Link>
      </header>
      {workspace === "sample" && (
        <div className="banner banner-sample" role="status">
          <span>
            <strong>Sample workspace.</strong> <span className="wide-only-inline">Everything here is fictional and kept apart from your own records.</span>
            <span className="narrow-only-inline">Fictional data.</span>
          </span>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setWorkspace("owner");
              clearCache();
            }}
          >
            <span className="wide-only-inline">Back to my workspace</span>
            <span className="narrow-only-inline">Leave</span>
          </button>
        </div>
      )}
      {!online && (
        <div className="banner" role="status">
          <strong>You are offline.</strong> Richard runs on this machine, so your records still open. Source refreshes will fail until you reconnect.
        </div>
      )}
      {area === "me" && <LensRow items={ME_LENSES} path={path} label="Me" />}
      {area === "ai" && <LensRow items={AI_LENSES} path={path} label="AI" />}
      <main id="main" tabIndex={-1} data-workspace={workspace} data-area={area}>
        {/* Remount on workspace change so no owner state leaks into the sample view. */}
        <div key={workspace}>
          {visited ? (
            resolve(path)
          ) : (
            <div className="page">
              <Skeleton lines={8} />
            </div>
          )}
        </div>
      </main>
      <nav className="tabbar" aria-label="Primary, mobile">
        {primary}
        <button type="button" onClick={() => openCapture()}>
          <Plus size={16} aria-hidden="true" /> Capture
        </button>
      </nav>
      {shell.palette && <Palette />}
      <Capture />
      <Toaster />
    </>
  );
}
