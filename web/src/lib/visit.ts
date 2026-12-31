// One visit per app open and workspace (CONTRACT §9). "New since your last visit" is worked out
// from it, so views wait for it before they fetch.
import { useEffect, useSyncExternalStore } from "react";
import { request } from "./api";
import { useWorkspace, type Workspace } from "./prefs";
import type { Visit } from "./types";

const results = new Map<Workspace, Visit | null>(); // null: the request failed
const started = new Set<Workspace>();
const listeners = new Set<() => void>();
const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => listeners.delete(f);
};

function useResult(): Visit | null | undefined {
  const workspace = useWorkspace();
  return useSyncExternalStore(subscribe, () => results.get(workspace));
}

/** Records the visit once and says when that has happened. Used by the app shell. */
export function useVisit(): boolean {
  const workspace = useWorkspace();
  useEffect(() => {
    if (started.has(workspace)) return;
    started.add(workspace);
    void request<Visit>("POST", "/visit", {}, workspace)
      .catch(() => null)
      .then((visit) => {
        results.set(workspace, visit);
        listeners.forEach((f) => f());
      });
  }, [workspace]);
  return useResult() !== undefined;
}

/** The last visit, or null on a first one, when nothing should be marked as new. */
export const usePreviousVisit = () => useResult()?.previous_visit_at ?? null;
