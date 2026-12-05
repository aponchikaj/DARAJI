// Badge for the inspector's sampling (AI-71): "3/3 agreed" or a warning when the samples split.
import type { InspectionDetail } from "@/api/schemas";

export type AgreementBadge =
  { tone: "ok"; ratio: string } | { tone: "warn"; ratio: string | null };

/** null for a mock or single-sample verdict. Only an "n/m" inside `agreement` is trusted. */
export function agreementBadge(i: InspectionDetail): AgreementBadge | null {
  if (!i.samples || i.samples < 2 || !i.agreement) return null;
  if (i.agreement === "single") return null;
  const m = /(\d+)\/(\d+)/.exec(i.agreement);
  if (!m) return { tone: "warn", ratio: null };
  return m[1] === m[2]
    ? { tone: "ok", ratio: `${m[1]}/${m[2]}` }
    : { tone: "warn", ratio: `${m[1]}/${m[2]}` };
}
