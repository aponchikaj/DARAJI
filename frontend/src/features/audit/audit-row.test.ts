import { describe, expect, it } from "vitest";

import { auditFixture } from "@/api/fixtures";
import { AuditPage } from "@/api/schemas";

import { actorKind, filterEntries, shortHash } from "./audit-row";

const { entries } = AuditPage.parse(auditFixture);

describe("audit rows", () => {
  it.each([
    ["shopper", "agent"],
    ["policy", "policy"],
    ["payments", "payments"],
    ["inspector", "inspector"],
    ["human", "human"],
    ["merchant_b", "merchant"],
    ["orchestrator", "system"],
  ])("%s -> %s", (actor, kind) => expect(actorKind(actor)).toBe(kind));

  it("short hash", () => expect(shortHash("a".repeat(64))).toBe("aaaaaaaa…"));

  it("filters by order and actor kind", () => {
    expect(
      filterEntries(entries, { orderId: "ORD-1001" }).map((e) => e.seq),
    ).toEqual([2]);
    expect(
      filterEntries(entries, { actor: "human" }).map((e) => e.seq),
    ).toEqual([1]);
    expect(filterEntries(entries, {}).length).toBe(2);
  });
});
