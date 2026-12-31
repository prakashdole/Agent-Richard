// Global overlays (search palette, capture sheet) that any view can open.
import { useSyncExternalStore } from "react";

export type CaptureTab = "activity" | "conversation" | "experiment" | "link" | "project";
export type ShellState = { palette: boolean; capture: CaptureTab | null };

let state: ShellState = { palette: false, capture: null };
const listeners = new Set<() => void>();
const set = (next: ShellState) => {
  state = next;
  listeners.forEach((f) => f());
};

export const openPalette = () => set({ palette: true, capture: null });
export const openCapture = (tab: CaptureTab = "activity") => set({ palette: false, capture: tab });
export const closeOverlays = () => set({ palette: false, capture: null });
export const useShell = () =>
  useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => listeners.delete(f);
    },
    () => state,
  );

export const ME_LENSES: [string, string][] = [
  ["/me", "Overview"],
  ["/me/activity", "Activity"],
  ["/me/conversations", "Conversations"],
  ["/me/knowledge", "Knowledge"],
  ["/me/gaps", "Gaps"],
  ["/me/ai-use", "AI use"],
  ["/me/projects", "Projects"],
  ["/me/experiments", "Experiments"],
  ["/me/library", "Library"],
  ["/me/analytics", "Analytics"],
];
export const AI_LENSES: [string, string][] = [
  ["/ai", "Feed"],
  ["/ai/models", "Models"],
  ["/ai/capabilities", "Capabilities"],
  ["/ai/papers", "Papers"],
  ["/ai/radar", "Radar"],
  ["/ai/benchmarks", "Benchmarks"],
  ["/ai/compute", "Compute"],
  ["/ai/github", "GitHub"],
  ["/ai/products", "Products"],
  ["/ai/industry", "Industry"],
  ["/ai/pricing", "Pricing"],
  ["/ai/social", "Social"],
  ["/ai/watchlists", "Watchlists"],
];
