// ⌘K: universal search over GET /search, plus navigation and actions. Native <dialog> + listbox.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { post } from "../lib/api";
import { fmtDay, words } from "../lib/format";
import { getTheme, nextTheme, setTheme, themeLabel } from "../lib/prefs";
import { useApi } from "../lib/query";
import { navigate } from "../lib/router";
import { AI_LENSES, closeOverlays, ME_LENSES, openCapture, useShell } from "../lib/shell";
import type { Page, SearchHit } from "../lib/types";
import { Dialog, toast } from "../ui/ui";

type Item = { key: string; group: string; title: string; detail?: string; entity?: string; run: () => void };

const go = (to: string) => () => {
  closeOverlays();
  navigate(to);
};

function commands(): Item[] {
  const places: [string, string][] = [
    ["/", "Today"],
    ...ME_LENSES.map(([to, label]): [string, string] => [to, `Me: ${label}`]),
    ["/me/import", "Me: Import conversations"],
    ...AI_LENSES.map(([to, label]): [string, string] => [to, `AI: ${label}`]),
    ["/briefing/day", "Daily briefing"],
    ["/briefing/week", "Weekly briefing"],
    ["/briefing/month", "Monthly summary"],
    ["/settings", "Settings"],
  ];
  const capture: [Parameters<typeof openCapture>[0], string][] = [
    ["activity", "Log activity"],
    ["conversation", "Paste a conversation"],
    ["experiment", "Add an experiment"],
    ["link", "Save a link or resource"],
    ["project", "Add a project"],
  ];
  return [
    ...capture.map(([tab, title]): Item => ({ key: `c-${tab}`, group: "Capture", title, run: () => openCapture(tab) })),
    ...places.map(([to, title]): Item => ({ key: `go-${to}`, group: "Go to", title, run: go(to) })),
    {
      key: "refresh",
      group: "Actions",
      title: "Refresh sources",
      run: () => {
        closeOverlays();
        post("/refresh").then(
          () => toast("Refresh started."),
          (e: Error) => toast(e.message, { error: true }),
        );
      },
    },
    { key: "theme", group: "Actions", title: `Switch theme (${themeLabel[getTheme()].replace("Theme: ", "now ")})`, run: () => setTheme(nextTheme(getTheme())) },
  ];
}

export function Palette() {
  const { palette: open } = useShell();
  return (
    <Dialog open={open} onClose={closeOverlays} title="Search">
      {open && <PaletteBody />}
    </Dialog>
  );
}

function PaletteBody() {
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [index, setIndex] = useState(0);
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    const timer = setTimeout(() => setTerm(text.trim()), 160);
    return () => clearTimeout(timer);
  }, [text]);
  const search = useApi<Page<SearchHit>>(term.length >= 2 ? "/search" : null, { q: term, limit: 30 });

  const items = useMemo(() => {
    const needle = text.trim().toLowerCase();
    const hits: Item[] = (term === text.trim() ? (search.data?.items ?? []) : []).map((hit) => ({
      key: `${hit.entity_type}-${hit.entity_id}`,
      group: words(hit.entity_type).replace(/([^aeiou])y$/, "$1ie") + "s",
      title: hit.title,
      entity: hit.entity_type,
      detail: [hit.day ? fmtDay(hit.day) : "", hit.snippet.replace(/<\/?b>|\[|\]/g, "")].filter(Boolean).join(" · "),
      run: go(hit.route),
    }));
    // Results keep the server's ranking but are grouped by type.
    hits.sort((a, b) => hits.findIndex((h) => h.group === a.group) - hits.findIndex((h) => h.group === b.group));
    const rest = commands().filter((c) => !needle || c.title.toLowerCase().includes(needle));
    return needle ? [...hits, ...rest] : rest;
  }, [text, term, search.data]);

  useEffect(() => setIndex(0), [term, text]);
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [index]);

  const keys = (event: KeyboardEvent) => {
    if (event.key === "ArrowDown") setIndex((i) => Math.min(items.length - 1, i + 1));
    else if (event.key === "ArrowUp") setIndex((i) => Math.max(0, i - 1));
    else if (event.key === "Enter") items[index]?.run();
    else return;
    event.preventDefault();
  };

  const status = search.error
    ? `Search failed: ${search.error.message}`
    : term.length >= 2 && search.loading
      ? "Searching…"
      : term.length >= 2 && search.data && !search.data.items.length
        ? "Nothing of yours or in AI news matches that."
        : "";

  let group = "";
  return (
    <div className="palette">
      <input
        autoFocus
        // Not type="search": there, the first Escape only clears the text instead of closing.
        type="text"
        enterKeyHint="go"
        autoComplete="off"
        role="combobox"
        aria-label="Search everything"
        aria-expanded="true"
        aria-controls="palette-list"
        aria-activedescendant={items[index] ? `opt-${index}` : undefined}
        placeholder="Search developments, conversations, projects… or type a command"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={keys}
      />
      <p className="small muted palette-status" aria-live="polite">
        {status}
      </p>
      <ul id="palette-list" role="listbox" aria-label="Results" ref={list}>
        {items.map((item, i) => {
          const heading = item.group !== group ? (group = item.group) : null;
          return (
            <li key={item.key} role="presentation">
              {heading && (
                <p className="palette-group" aria-hidden="true">
                  {heading}
                </p>
              )}
              <div id={`opt-${i}`} role="option" data-entity={item.entity} aria-selected={i === index} onMouseMove={() => setIndex(i)} onClick={item.run}>
                <span>{item.title}</span>
                {item.detail && <small>{item.detail}</small>}
              </div>
            </li>
          );
        })}
      </ul>
      <p className="small muted palette-keys" aria-hidden="true">
        <kbd>↑</kbd> <kbd>↓</kbd> move <kbd>Enter</kbd> open <kbd>Esc</kbd> close
      </p>
    </div>
  );
}
