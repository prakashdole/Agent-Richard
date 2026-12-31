// Alerts: breaking developments, price drops, watchlist and source notices.
import { Bell } from "lucide-react";
import { useState } from "react";
import { post } from "../lib/api";
import { fmtAgo, words } from "../lib/format";
import { invalidate, useApi } from "../lib/query";
import { Link } from "../lib/router";
import type { Alert, Page } from "../lib/types";
import { Dialog, Empty, Load, useAction } from "../ui/ui";

export const alertList = (data: Page<Alert> | Alert[] | undefined): Alert[] => (Array.isArray(data) ? data : (data?.items ?? []));

export function AlertsButton() {
  const [open, setOpen] = useState(false);
  const q = useApi<Page<Alert> | Alert[]>("/alerts", { unseen: true });
  const action = useAction();
  const items = alertList(q.data);
  const count = items.filter((a) => !a.seen_at).length;
  const seen = (path: string) => action.run(() => post(path)).then(() => invalidate("/alerts", "/home"));

  return (
    <>
      <button type="button" className="icon-btn" aria-label={count ? `Alerts, ${count} unseen` : "Alerts"} onClick={() => setOpen(true)}>
        <Bell size={18} aria-hidden="true" />
        {count > 0 && <span className="dot-count">{count > 9 ? "9+" : count}</span>}
      </button>
      <Dialog open={open} onClose={() => setOpen(false)} title="Alerts" side>
        <Load q={q} empty={() => !items.length} emptyView={<Empty>No unseen alerts. Breaking news, price drops and watchlist activity appear here after a source refresh.</Empty>}>
          {() => (
            <>
              <button type="button" className="btn" disabled={action.busy} onClick={() => void seen("/alerts/seen")}>
                Mark all seen
              </button>
              <ul className="ledger">
                {items.map((a) => (
                  <li key={a.id} className="entry">
                    <p className="entry-meta">
                      <span>{words(a.kind)}</span>
                      <time dateTime={a.created_at}>{fmtAgo(a.created_at)}</time>
                    </p>
                    <h3>{a.ref?.route ? <Link to={a.ref.route} onClick={() => setOpen(false)}>{a.title}</Link> : a.title}</h3>
                    {a.body && <p className="entry-summary">{a.body}</p>}
                    <button type="button" className="linkish" onClick={() => void seen(`/alerts/${a.id}/seen`)}>
                      Mark seen
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Load>
      </Dialog>
    </>
  );
}
