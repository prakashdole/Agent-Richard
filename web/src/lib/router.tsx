// History API router: patterns, links, filters in the URL, and scroll + focus restore on Back.
import { useCallback, useLayoutEffect, useSyncExternalStore, type AnchorHTMLAttributes, type MouseEvent } from "react";

export type Location = { path: string; search: string; hash: string; key: string; action: "load" | "push" | "replace" | "pop" };

const listeners = new Set<() => void>();
const memory = new Map<string, { scroll: number; focus: string | null }>();
const newKey = () => Math.random().toString(36).slice(2, 10);

function snapshot(action: Location["action"]): Location {
  return { path: location.pathname, search: location.search, hash: location.hash, key: history.state?.key ?? "start", action };
}
history.scrollRestoration = "manual";
// Every entry carries a key, so an entry without one can only be an in-page anchor.
if (!history.state?.key) history.replaceState({ key: "start" }, "");
let current = snapshot("load");

function remember() {
  const active = document.activeElement;
  const focus = active instanceof HTMLAnchorElement ? active.getAttribute("href") : null;
  memory.set(current.key, { scroll: window.scrollY, focus });
}
const emit = () => listeners.forEach((f) => f());

export function navigate(to: string, options: { replace?: boolean } = {}) {
  if (!options.replace) remember();
  const key = options.replace ? current.key : newKey();
  history[options.replace ? "replaceState" : "pushState"]({ key }, "", to);
  current = snapshot(options.replace ? "replace" : "push");
  emit();
}
window.addEventListener("popstate", (event) => {
  if (event.state === null) {
    history.replaceState({ key: current.key }, "");
    current = { ...current, hash: location.hash };
    return;
  }
  remember();
  current = snapshot("pop");
  emit();
});

const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => listeners.delete(f);
};
export const useLocation = () => useSyncExternalStore(subscribe, () => current);

/** Params for a pattern like "/me/projects/:id", or null when the path does not match. */
export function matchPath(pattern: string, path: string): Record<string, string> | null {
  const want = pattern.split("/");
  const have = path.replace(/\/+$/, "").split("/");
  if (pattern === "/") return path === "/" ? {} : null;
  if (want.length !== have.length) return null;
  const params: Record<string, string> = {};
  for (let i = 0; i < want.length; i++) {
    if (want[i].startsWith(":")) {
      if (!have[i]) return null;
      params[want[i].slice(1)] = decodeURIComponent(have[i]);
    } else if (want[i] !== have[i]) return null;
  }
  return params;
}

/** Restore scroll and focus on Back; start at the top on a new page. */
export function useScrollMemory(loc: Location) {
  useLayoutEffect(() => {
    if (loc.action === "replace" || loc.action === "load") return;
    if (loc.action === "push") {
      if (loc.hash) return;
      window.scrollTo(0, 0);
      document.getElementById("main")?.focus({ preventScroll: true });
      return;
    }
    const saved = memory.get(loc.key);
    if (!saved) return;
    let frame = 0;
    let tries = 0;
    // The page may still be growing while cached or fresh data renders.
    const restore = () => {
      const link = saved.focus ? document.querySelector<HTMLAnchorElement>(`#main a[href="${CSS.escape(saved.focus)}"]`) : null;
      const tallEnough = document.documentElement.scrollHeight - window.innerHeight >= saved.scroll - 2;
      if ((tallEnough && (!saved.focus || link)) || tries++ > 90) {
        window.scrollTo(0, saved.scroll);
        if (link) link.focus({ preventScroll: true });
        else document.getElementById("main")?.focus({ preventScroll: true });
        return;
      }
      frame = requestAnimationFrame(restore);
    };
    restore();
    return () => cancelAnimationFrame(frame);
  }, [loc.key, loc.action, loc.hash]);
}

/** Filters live in the query string so they survive Back and can be linked. */
export function useFilters(): [URLSearchParams, (patch: Record<string, string | null>) => void] {
  const loc = useLocation();
  const set = useCallback((patch: Record<string, string | null>) => {
    const next = new URLSearchParams(window.location.search);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    const text = next.toString();
    navigate(window.location.pathname + (text ? `?${text}` : ""), { replace: true });
  }, []);
  return [new URLSearchParams(loc.search), set];
}

export function Link({ to, onClick, ...props }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a
      {...props}
      href={to}
      onClick={(event: MouseEvent<HTMLAnchorElement>) => {
        onClick?.(event);
        if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate(to);
      }}
    />
  );
}
