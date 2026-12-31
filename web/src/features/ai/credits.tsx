// Data used under a licence says so wherever it is shown (Epoch AI is CC BY 4.0).
import type { Attribution } from "../../lib/types";
import { External } from "../../ui/ui";

export function Credits({ items }: { items: (Attribution | null | undefined)[] | undefined }) {
  const unique = [...new Map((items ?? []).filter((a): a is Attribution => !!a).map((a) => [`${a.source_name} ${a.licence}`, a])).values()];
  if (!unique.length) return null;
  return (
    <>
      {unique.map((a) => (
        <p key={`${a.source_name} ${a.licence}`} className="credit">
          Data from <External url={a.source_url}>{a.source_name}</External>, licensed <External url={a.licence_url}>{a.licence}</External>.
        </p>
      ))}
    </>
  );
}
