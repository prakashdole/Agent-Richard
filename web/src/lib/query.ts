// A small stale-while-revalidate cache. Keeping responses around is also what lets
// "Back" restore a list at the same scroll position without refetching first.
import { useCallback, useEffect, useSyncExternalStore } from "react";
import { ApiError, request, withQuery, type Params } from "./api";
import { getWorkspace, useWorkspace, type Workspace } from "./prefs";

type Entry = { data?: unknown; error?: ApiError; loading: boolean; dirty: boolean; at: number };

const cache = new Map<string, Entry>();
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((f) => f());
const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => listeners.delete(f);
};
const pathOf = (key: string) => key.slice(key.indexOf(" ") + 1);

function load(key: string, workspace: Workspace) {
  const current = cache.get(key);
  if (current?.loading) return;
  cache.set(key, { data: current?.data, error: current?.error, at: current?.at ?? 0, loading: true, dirty: false });
  emit();
  request("GET", pathOf(key), undefined, workspace)
    .then((data) => {
      cache.set(key, { data, loading: false, dirty: cache.get(key)?.dirty ?? false, at: Date.now() });
    })
    .catch((error: ApiError) => {
      const entry = cache.get(key);
      cache.set(key, { data: entry?.data, error, loading: false, dirty: entry?.dirty ?? false, at: entry?.at ?? 0 });
    })
    .finally(emit);
}

export type Query<T> = {
  data: T | undefined;
  error: ApiError | undefined;
  loading: boolean;
  refreshing: boolean;
  stale: boolean;
  updatedAt: number;
  reload: () => void;
};

export function useApi<T>(path: string | null, params?: Params): Query<T> {
  const workspace = useWorkspace();
  const key = path === null ? null : `${workspace} ${withQuery(path, params)}`;
  const entry = useSyncExternalStore(subscribe, () => (key ? cache.get(key) : undefined));

  useEffect(() => {
    if (!key) return;
    const current = cache.get(key);
    // Fetch when new, invalidated, failed, or older than 30 seconds on (re)mount.
    if (!current || current.dirty || current.error || (current.at && Date.now() - current.at > 30_000)) load(key, workspace);
  }, [key, workspace]);

  useEffect(() => {
    if (key && entry?.dirty && !entry.loading) load(key, workspace);
  }, [key, workspace, entry?.dirty, entry?.loading]);

  const reload = useCallback(() => {
    if (key) load(key, workspace);
  }, [key, workspace]);

  return {
    data: entry?.data as T | undefined,
    error: entry?.error,
    loading: key !== null && (!entry || (entry.loading && entry.data === undefined)),
    refreshing: !!entry?.loading,
    stale: !!entry?.error && entry.data !== undefined,
    updatedAt: entry?.at ?? 0,
    reload,
  };
}

/** Mark cached responses whose path starts with a prefix as out of date. No prefix means all. */
export function invalidate(...prefixes: string[]) {
  for (const [key, entry] of cache) {
    if (!prefixes.length || prefixes.some((p) => pathOf(key).startsWith(p))) cache.set(key, { ...entry, dirty: true });
  }
  emit();
}

export function clearCache() {
  cache.clear();
  emit();
}

/** Optimistically rewrite every cached object that matches, in the active workspace. */
export function patchCached(match: (value: Record<string, unknown>) => boolean, change: (value: Record<string, unknown>) => Record<string, unknown>) {
  const visit = (value: unknown): unknown => {
    if (Array.isArray(value)) {
      const next = value.map(visit);
      return next.some((v, i) => v !== value[i]) ? next : value;
    }
    if (!value || typeof value !== "object") return value;
    let object = value as Record<string, unknown>;
    for (const [k, v] of Object.entries(object)) {
      const next = visit(v);
      if (next !== v) object = { ...object, [k]: next };
    }
    return match(object) ? change(object) : object;
  };
  const prefix = `${getWorkspace()} `;
  for (const [key, entry] of cache) {
    if (!key.startsWith(prefix) || entry.data === undefined) continue;
    const data = visit(entry.data);
    if (data !== entry.data) cache.set(key, { ...entry, data });
  }
  emit();
}
