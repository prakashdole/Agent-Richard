// Times arrive as UTC ISO strings; calendar days arrive as "YYYY-MM-DD" in the owner's timezone.
let timezone = "Asia/Kolkata";
let serverOffsetMs = 0;

let syncedAt = "";
/** Follow the server's clock and timezone (tests and demos freeze the server clock). */
export function setServerClock(nowIso: string, tz: string) {
  timezone = tz || timezone;
  // Read each server time once: cached data re-rendered tomorrow must not turn the clock back.
  if (nowIso === syncedAt) return;
  syncedAt = nowIso;
  serverOffsetMs = Date.parse(nowIso) - Date.now();
}
export const setTimezone = (tz: string) => {
  timezone = tz || timezone;
};
export const now = () => new Date(Date.now() + serverOffsetMs);
export const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(now());
/** The owner's calendar day for a timestamp; a bare day (or nothing) is returned as it is. */
export const dayOf = (value: string) => (value.length <= 10 ? value : new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(new Date(value)));

const format = (value: Date, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: timezone, ...options }).format(value).replace(",", "");

/** "Tue 29 Dec" for a day or a timestamp. */
export function fmtDay(value: string, withYear = false): string {
  const date = new Date(value.length === 10 ? `${value}T12:00:00Z` : value);
  const year = withYear || date.getUTCFullYear() !== now().getUTCFullYear() ? { year: "numeric" as const } : {};
  return new Intl.DateTimeFormat("en-GB", { timeZone: value.length === 10 ? "UTC" : timezone, weekday: "short", day: "numeric", month: "short", ...year })
    .format(date)
    .replace(",", "");
}
/** "Tue 29 Dec, 21:40" */
export function fmtDateTime(value: string): string {
  return `${fmtDay(value)}, ${format(new Date(value), { hour: "2-digit", minute: "2-digit", hourCycle: "h23" })}`;
}
export function fmtAgo(value: string): string {
  const minutes = Math.round((now().getTime() - Date.parse(value)) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)} h ago`;
  const days = Math.floor(minutes / 1440);
  return days < 14 ? `${days} d ago` : fmtDay(value);
}
export function addDays(day: string, n: number): string {
  const date = new Date(`${day}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + n);
  return date.toISOString().slice(0, 10);
}
export const weekday = (day: string) => (new Date(`${day}T12:00:00Z`).getUTCDay() + 6) % 7; // Monday = 0

export const fmtNum = (n: number, digits = 1) => new Intl.NumberFormat("en-GB", { maximumFractionDigits: digits }).format(n);
export const fmtCompact = (n: number) => new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n);
export const fmtUsd = (n: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: n !== 0 && Math.abs(n) < 1 ? 3 : 2, maximumFractionDigits: n !== 0 && Math.abs(n) < 1 ? 4 : 2 }).format(n);
export const fmtPct = (share: number) => `${Math.round(share * 100)}%`;
export function fmtMinutes(minutes: number): string {
  if (!minutes) return "0 min";
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  return h ? (m ? `${h} h ${m} min` : `${h} h`) : `${m} min`;
}
export const plural = (n: number, one: string, many = `${one}s`) => `${fmtNum(n, 0)} ${n === 1 ? one : many}`;
/** Server notes name a source's role in lower case ("disagreement: …", "Added: repost from …"); capitalise it. */
export const roleLabel = (text: string) =>
  text.replace(/(^|: )(origin|repost|replication|disagreement|update|coverage)(?=: | from )/, (_, lead: string, role: string) => lead + role.charAt(0).toUpperCase() + role.slice(1));
/** "model_release" -> "Model release" */
export const words = (value: string) => {
  const text = value.replace(/[_-]+/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const kindLabel: Record<string, string> = {
  model_release: "Model", capability: "Capability", paper: "Paper", technology: "Technology", benchmark: "Benchmark",
  hardware: "Hardware", inference: "Inference", repo: "Repository", product: "Product", industry: "Industry",
  pricing: "Pricing", social: "Discussion", other: "Other",
};
export const domainLabel: Record<string, string> = {
  mathematics: "Mathematics", "machine-learning": "Machine learning", "deep-learning": "Deep learning", llms: "LLMs",
  architectures: "Architectures", "ai-training": "AI training", inference: "Inference", "gpu-computing": "GPU computing",
  "distributed-computing": "Distributed computing", "ai-agents": "AI agents", multimodal: "Multimodal AI",
  research: "Research", engineering: "Engineering", business: "Business",
};
export const statusLabel: Record<string, string> = {
  unexplored: "Unexplored", encountered: "Encountered", explored: "Explored", understood: "Understood",
  applied: "Applied", implemented: "Implemented", verified: "Verified", needs_attention: "Needs attention",
};

/** Web route for a search hit or entity reference; the server's route wins when present. */
export const safeExternal = (url: string | null | undefined): string | null => (url && /^https?:\/\//i.test(url) ? url : null);
export const isInstagram = (url: string) => /(^|\/\/|\.)(instagram\.com|instagr\.am|ig\.me)(\/|$|:)/i.test(url.trim());
export const host = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};
