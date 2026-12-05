import type { EvidenceCheck } from "@/api/schemas";

/** Failed checks first, otherwise the backend order (which follows the chain). */
export function orderChecks(checks: EvidenceCheck[]): EvidenceCheck[] {
  return [...checks.filter((c) => !c.ok), ...checks.filter((c) => c.ok)];
}
