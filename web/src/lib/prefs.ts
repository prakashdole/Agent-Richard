import { useSyncExternalStore } from "react";

export type Workspace = "owner" | "sample";
export type Theme = "auto" | "light" | "dark";

const listeners = new Set<() => void>();
const emit = () => listeners.forEach((f) => f());
const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => listeners.delete(f);
};

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function write(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* private mode: the choice lasts for this tab only */
  }
}

let workspace: Workspace = read("richard.workspace") === "sample" ? "sample" : "owner";
let theme: Theme = (read("richard.theme") as Theme) || "auto";

export const getWorkspace = () => workspace;
export function setWorkspace(next: Workspace) {
  workspace = next;
  write("richard.workspace", next);
  emit();
}
export const useWorkspace = () => useSyncExternalStore(subscribe, getWorkspace);

export const getTheme = () => theme;
export function setTheme(next: Theme) {
  theme = next;
  write("richard.theme", next);
  if (next === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = next;
  emit();
}
export const useTheme = () => useSyncExternalStore(subscribe, getTheme);
export const nextTheme = (t: Theme): Theme => (t === "auto" ? "light" : t === "light" ? "dark" : "auto");
export const themeLabel: Record<Theme, string> = { auto: "Theme: follows system", light: "Theme: paper", dark: "Theme: night desk" };
