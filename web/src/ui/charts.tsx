// Small hand-drawn charts. Each one has a text or table equivalent; none is decorative.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { addDays, fmtDay, fmtMinutes, fmtNum, plural, weekday, words } from "../lib/format";
import type { HeatmapDay } from "../lib/types";

export function Sparkline({ values, label, width = 88, height = 22 }: { values: number[]; label: string; width?: number; height?: number }) {
  if (values.length < 2) return <span className="muted small">not enough weeks yet</span>;
  const max = Math.max(1, ...values);
  const step = (width - 4) / (values.length - 1);
  const points = values.map((v, i) => [2 + i * step, height - 2 - (v / max) * (height - 4)] as const);
  const [x, y] = points[points.length - 1];
  return (
    <svg className="spark" width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${label}: ${values.join(", ")}`}>
      <polyline points={points.map((p) => p.join(",")).join(" ")} />
      <circle cx={x} cy={y} r="2" />
    </svg>
  );
}

export type Bar = { key: string; label: string; value: number; text?: string; href?: string };

export function Bars({ rows, caption }: { rows: Bar[]; caption: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <table className="bars">
      <caption className="sr-only">{caption}</caption>
      <tbody>
        {rows.map((row) => (
          <tr key={row.key}>
            <th scope="row">{row.label}</th>
            <td aria-hidden="true">
              <i style={{ width: `${(row.value / max) * 100}%` }} />
            </td>
            <td className="num">{row.text ?? fmtNum(row.value)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const describe = (day: string, d: HeatmapDay | undefined) =>
  `${fmtDay(day, true)}: ${d?.count ? `${plural(d.count, "activity", "activities")}, ${fmtMinutes(d.minutes)}` : "nothing recorded"}`;

/** Contribution heatmap. Arrow keys move by day (up, down) and week (left, right); Enter opens a day. */
export function Heatmap({ days, to, weeks = 53, onSelect }: { days: HeatmapDay[]; to: string; weeks?: number; onSelect?: (day: string) => void }) {
  const byDay = useMemo(() => new Map(days.map((d) => [d.day, d])), [days]);
  const start = addDays(to, -((weeks - 1) * 7 + weekday(to)));
  const cells = useMemo(() => {
    const list: string[] = [];
    for (let d = start; d <= to; d = addDays(d, 1)) list.push(d);
    return list;
  }, [start, to]);
  const [focus, setFocus] = useState(to);
  const grid = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  // On narrow screens, start at the newest week. (A block body: scrollTo returns a promise in new browsers.)
  useEffect(() => {
    scroller.current?.scrollTo({ left: scroller.current.scrollWidth });
  }, []);
  const months = cells.filter((d, i) => i % 7 === 0 && d.slice(8) <= "07");
  const active = days.filter((d) => d.count > 0 && d.day >= start && d.day <= to).sort((a, b) => b.day.localeCompare(a.day));

  const move = (event: KeyboardEvent) => {
    const delta = { ArrowUp: -1, ArrowDown: 1, ArrowLeft: -7, ArrowRight: 7 }[event.key];
    if (delta === undefined) return;
    event.preventDefault();
    const next = addDays(focus, delta);
    if (next < start || next > to) return;
    setFocus(next);
    grid.current?.querySelector<HTMLButtonElement>(`[data-day="${next}"]`)?.focus();
  };

  const cell = (day: string) => {
    const d = byDay.get(day);
    const level = d?.level ?? 0;
    return onSelect ? (
      <button key={day} type="button" data-day={day} data-level={level} tabIndex={day === focus ? 0 : -1} aria-label={describe(day, d)} title={describe(day, d)} onClick={() => onSelect(day)} onFocus={() => setFocus(day)} />
    ) : (
      <i key={day} data-level={level} title={describe(day, d)} />
    );
  };

  const summary = `${plural(active.length, "active day")} between ${fmtDay(start, true)} and ${fmtDay(to, true)}`;
  if (!onSelect)
    return (
      <div className="heatmap heatmap-compact" role="img" aria-label={summary}>
        <div className="heat-grid">{cells.map(cell)}</div>
      </div>
    );
  return (
    <div className="heatmap">
      <div className="scroller" role="region" aria-label="Activity heatmap" ref={scroller}>
        <div className="heat-months" aria-hidden="true" style={{ gridTemplateColumns: `repeat(${weeks}, var(--cell))` }}>
          {months.map((d) => (
            <span key={d} style={{ gridColumnStart: Math.floor(cells.indexOf(d) / 7) + 1 }}>
              {new Date(`${d}T12:00:00Z`).toLocaleString("en-GB", { month: "short", timeZone: "UTC" })}
            </span>
          ))}
        </div>
        <div className="heat-grid" role="group" aria-label={`${summary}. Arrow keys move between days.`} ref={grid} onKeyDown={move}>
          {cells.map(cell)}
        </div>
      </div>
      <p className="heat-key small muted">
        {summary}.
        <span className="heat-scale" aria-hidden="true">
          Less
          {[0, 1, 2, 3, 4].map((l) => (
            <i key={l} data-level={l} />
          ))}
          More
        </span>
      </p>
      <details className="as-table">
        <summary>Show as a table</summary>
        {active.length ? (
          <div className="scroller" role="region" aria-label="Active days" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th scope="col">Day</th>
                  <th scope="col" className="num">Activities</th>
                  <th scope="col" className="num">Time</th>
                  <th scope="col">Kinds</th>
                </tr>
              </thead>
              <tbody>
                {active.map((d) => (
                  <tr key={d.day}>
                    <th scope="row">{fmtDay(d.day, true)}</th>
                    <td className="num">{d.count}</td>
                    <td className="num">{fmtMinutes(d.minutes)}</td>
                    <td>{Object.entries(d.kinds).map(([k, n]) => `${words(k)} ${n}`).join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted">No active days in this range.</p>
        )}
      </details>
    </div>
  );
}
