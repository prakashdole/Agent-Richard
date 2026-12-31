# Richard web: design notes

## 1. Direction: the ledger

Richard is a two-sided ledger. The left side is what happened in AI. The right side is what you did. The gutter between them carries the links: a development that touches a project, experiment, concept or open question is joined to it by a hairline, with the reason in words.

| Choice | Decision | Reason |
|---|---|---|
| Canvas | Warm paper, ink text, hairline rules between entries. A "night desk" dark theme follows the system setting, with a manual switch. | An hour of reading should be easy on the eyes; rules replace card chrome. |
| Accent | One highlighter yellow, used only for "new since your last visit" and values that just changed. Headlines are marked in the Feed and the model list, where only some items are new. Today lists what just arrived, so it marks none. | If it appears on everything, or for anything else, it stops meaning "look here". |
| Evidence | Six quiet ink colours, always next to a text label. | Colour never carries meaning on its own. |
| Type | Newsreader for the record (page titles, development titles, observation sentences). Inter for the interface. The system monospace for numbers, dates, IDs and shortcuts. | Three strict roles. Newsreader and Inter are self-hosted; mono uses no download. |
| Structure | Three destinations (Today, Me, AI), one quiet lens row inside Me and AI, search and capture everywhere. | Every route in CONTRACT section 10 resolves without a long sidebar. |
| Importance | Words ("Industry: high", "You: medium") with the reason sentence. No score badges. | DECISIONS D7. |
| Motion | A one-time highlighter sweep on new items, a number that ticks when a refresh changes it, a connector that draws once, a short reorder on sort. Nothing loops. `prefers-reduced-motion` removes all of it. | Motion only reports a change. |

### Tokens

| Token | Paper (light) | Night desk (dark) | Role |
|---|---|---|---|
| `--paper` | `#f5f3ed` | `#131311` | page |
| `--sheet` | `#fcfbf7` | `#1b1a17` | inputs, dialogs, tables |
| `--ink` | `#1a1914` | `#ece9de` | text |
| `--ink-2` | `#4a483f` | `#c2beb1` | secondary text |
| `--ink-3` | `#66635a` | `#a09c90` | meta text (4.5:1 or better on both canvases) |
| `--rule` | `#dcd8ca` | `#2f2d27` | hairline |
| `--marker` | `#ffe566` | `#e9d24a` | highlighter; text on it is always dark ink |

Type scale: 12 / 13 / 15 / 17 / 22 / 30 px (as rem, so 200% zoom works). Spacing: 4 / 8 / 12 / 16 / 24 / 40 / 64. Radius: 4px for controls, 10px for dialogs, nothing else rounded. No shadows except under dialogs.

## 2. Research actually retrieved (Frontend Inspo MCP, 2026-12-31)

The `frontend-inspo` MCP tools were called directly (`search_all`, `get_resource`). The lead's first pass replies were also read from the shared scratch folder.

| Source / id | What I retrieved | Taken | Changed | Licence |
|---|---|---|---|---|
| refero `b38702a0-75ab-474c-9106-00b624535825` (Ramp), <https://styles.refero.design/style/b38702a0-75ab-474c-9106-00b624535825> | Saved design.md: colours, type, layout, do and don't | One highlighter against monochrome; hairlines instead of shadows; left-aligned columns | My own marker yellow; it marks change, never a button | Reference only; the source site owns its brand |
| refero `90ce5883-bb24-4466-93f7-801cd617b0d1` (Linear), <https://styles.refero.design/style/90ce5883-bb24-4466-93f7-801cd617b0d1> | Saved design.md | Mono reserved for IDs, shortcuts and metadata; dark theme built from small surface steps | No near-black terminal look; paper is the default | Reference only |
| refero `418b374a-be64-44f0-b17e-1d45308c7e62` (Superhuman), <https://styles.refero.design/style/418b374a-be64-44f0-b17e-1d45308c7e62> | Search result and saved design.md header | Light-weight large headings on a warm canvas | No photography, no floating cards | Reference only |
| shadcn `command`, <https://ui.shadcn.com/> | Saved code (cmdk based) and search result | Grouped results with headings, arrow-key selection, shortcut hints | Written on a native `<dialog>` and a listbox; no cmdk | MIT |
| shadcn `drawer`, <https://ui.shadcn.com/> | `get_resource` code (vaul based) | A bottom sheet for capture on phones | Native `<dialog>` and CSS; right-hand sheet on desktop; no drag gesture, no vaul | MIT |
| shadcn `empty`, <https://ui.shadcn.com/> | `get_resource` code | The title, description, action structure of an empty state | Left-aligned, one sentence on how data arrives, no icon or dashed box | MIT |
| shadcn `table`, <https://ui.shadcn.com/> | `get_resource` code | A scroll wrapper around wide tables | The wrapper is a labelled, focusable region; tables collapse to rows on phones where that reads better | MIT |
| Magic UI `number-ticker`, <https://magicui.design/> | Saved code (motion spring) | A count animates only when its value changes | A few lines of `requestAnimationFrame`; no motion library; off under reduced motion | MIT |
| React Bits `ActivityRibbon-TS-CSS`, <https://reactbits.dev/> | Search result and saved code, description read | Show a sample next to the previous one | Weekly sparkline with "this week / last week" in words | MIT |
| Watermelon `animated-components/command-search`, `components/data-table-4` | Metadata only | Nothing copied | Confirms a filter bar above the table | Licence unclear: inspiration only |

Looked at and rejected: Canvas UI `heatmap-reveal-react` (a loading effect, not a contribution heatmap), React Bits `ChapterRail` (media chapters, not a dated timeline), Aceternity empty-state blocks (dotted canvases and image fans), Watermelon dashboards (equal stat cards).

No component source was copied into the app. The patterns above are re-implemented.

## 3. Dependencies

| Package | Why it is there |
|---|---|
| `react`, `react-dom` | UI |
| `lucide-react` | The few icons (search, capture, alerts, settings and row actions). Already installed. |
| `@fontsource-variable/inter`, `@fontsource-variable/newsreader` | Self-hosted fonts, no CDN |
| `openapi-typescript` (dev) | `npm run api:types` |

Removed: `@fontsource-variable/manrope` and `@lobehub/icons-static-svg` (unused). Not added: router, data-fetching, chart, motion, CSS framework and dialog libraries. A small router, a cache hook, hand-drawn SVG charts with table equivalents and the native `<dialog>` cover them.
