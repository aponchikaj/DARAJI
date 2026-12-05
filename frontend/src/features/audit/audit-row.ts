// Audit log rows: who acted (backend actor names) and filters.
import type { AuditEntry } from "@/api/schemas";

export const ACTOR_KINDS = [
  "agent",
  "policy",
  "payments",
  "inspector",
  "human",
  "merchant",
  "system",
] as const;
export type ActorKind = (typeof ACTOR_KINDS)[number];

/** Backend actors: shopper, policy, payments, inspector, human, orchestrator, merchant ids. */
export function actorKind(actor: string): ActorKind {
  if (actor === "shopper") return "agent";
  if (
    actor === "policy" ||
    actor === "payments" ||
    actor === "inspector" ||
    actor === "human"
  )
    return actor;
  if (actor.startsWith("merchant")) return "merchant";
  return "system";
}

export const shortHash = (h: string) => `${h.slice(0, 8)}…`;

export function filterEntries(
  entries: AuditEntry[],
  f: { orderId?: string; actor?: ActorKind | "" },
): AuditEntry[] {
  const order = f.orderId?.trim().toUpperCase();
  return entries.filter(
    (e) =>
      (!order || (e.order_id ?? "").toUpperCase().includes(order)) &&
      (!f.actor || actorKind(e.actor) === f.actor),
  );
}
