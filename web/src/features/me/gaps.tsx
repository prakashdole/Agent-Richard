// Gaps: Richard points them out with numbers and evidence. It does not teach.
import { domainLabel, fmtNum } from "../../lib/format";
import { useApi } from "../../lib/query";
import { Link } from "../../lib/router";
import type { EntityRef, Gap } from "../../lib/types";
import { Empty, Load, Page, Section } from "../../ui/ui";

const GROUPS: [string, string][] = [
  ["frequent_not_understood", "Met often, not yet understood"],
  ["repeated_asking", "Asked AI about repeatedly"],
  ["missing_math_foundation", "Missing mathematical foundations"],
  ["missing_prerequisite", "Missing prerequisites"],
  ["advanced_without_fundamentals", "Advanced use without the fundamentals"],
  ["practice_theory_mismatch", "Practice and theory do not match"],
  ["shallow_area", "Shallow areas"],
  ["industry_never_encountered", "Industry concepts you have never met"],
  ["stale_topic", "Not explored in months"],
  ["strong_area", "Strong areas"],
];

function Refs({ label, items }: { label: string; items: EntityRef[] }) {
  if (!items.length) return null;
  return (
    <p className="small">
      <span className="muted">{label}: </span>
      {items.map((r, i) => (
        <span key={`${r.id}-${i}`}>
          {i > 0 && ", "}
          <Link to={r.route}>{r.title}</Link>
        </span>
      ))}
    </p>
  );
}

/** The caveats every listed gap shares, or null when they differ and belong under each one. */
export const sharedCaveats = (gaps: Gap[]) => (gaps.every((g) => g.caveats.join() === gaps[0]?.caveats.join()) ? (gaps[0]?.caveats ?? []) : null);

export function Caveats({ items }: { items: string[] }) {
  return items.map((c) => (
    <p key={c} className="small muted">
      {c}
    </p>
  ));
}

export function Gaps() {
  const q = useApi<Gap[]>("/knowledge/gaps");
  return (
    <Page title="Gaps" meta="Where your record is thin, with the numbers behind each statement." narrow>
      <Load q={q} empty={(d) => !d.length} emptyView={<Empty>No gaps found. They are derived from imported conversations, activities, projects and experiments, so an empty record has none.</Empty>}>
        {(gaps) => (
          <>
            {GROUPS.map(([kind, title]) => {
              const items = gaps.filter((g) => g.kind === kind);
              if (!items.length) return null;
              return (
                <Section key={kind} title={title} count={items.length}>
                  <ul className="ledger">
                    {items.map((g) => (
                      <li key={g.id} className="entry">
                        <p className="entry-meta">
                          {g.concept ? <Link to={`/me/knowledge/${g.concept.slug}`}>{g.concept.name}</Link> : <span>{g.domain ? (domainLabel[g.domain] ?? g.domain) : g.title}</span>}
                        </p>
                        <p className="observation">{g.sentence}</p>
                        {g.numbers.length > 0 && (
                          <dl className="facts">
                            {g.numbers.map((n) => (
                              <div key={n.label}>
                                <dt>{n.label}</dt>
                                <dd>
                                  <span className="mono">
                                    {fmtNum(n.value)}
                                    {n.unit ? ` ${n.unit}` : ""}
                                  </span>
                                  <small>{n.basis}</small>
                                </dd>
                              </div>
                            ))}
                          </dl>
                        )}
                        <Refs label="Affects" items={g.blocks} />
                        <Refs label="Evidence" items={g.evidence} />
                        {!sharedCaveats(gaps) && <Caveats items={g.caveats} />}
                      </li>
                    ))}
                  </ul>
                </Section>
              );
            })}
            <Caveats items={sharedCaveats(gaps) ?? []} />
          </>
        )}
      </Load>
    </Page>
  );
}
