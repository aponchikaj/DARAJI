import { describe, expect, it } from "vitest";

import { auditFixture, orderFixture, stepsFixture } from "./fixtures";
import {
  auditContinues,
  isSettled,
  isStale,
  mergeAudit,
  mergeSteps,
  shouldFollow,
} from "./hooks";
import { AuditPage, OrderView, StepsPage } from "./schemas";

const audit = AuditPage.parse(auditFixture);
const steps = StepsPage.parse(stepsFixture);

describe("mergeAudit", () => {
  it("appends new entries and skips ones already held", () => {
    const [first, second] = audit.entries;
    const merged = mergeAudit(
      { ...audit, entries: [first] },
      { ...audit, entries: [first, second] },
    );
    expect(merged.entries.map((e) => e.seq)).toEqual([1, 2]);
  });

  it("takes chain status from the newest page", () => {
    expect(
      mergeAudit(audit, { chain_ok: false, broken_at: 2, entries: [] })
        .chain_ok,
    ).toBe(false);
  });
});

describe("mergeSteps", () => {
  it("updates a running step in place and appends new ones", () => {
    const done = {
      ...steps.steps[0],
      status: "done" as const,
      result_ka: "დაჯავშნილია",
    };
    const next = { ...done, i: 1, tool: "create_checkout" };
    const merged = mergeSteps(steps, {
      steps: [done, next],
      next: 2,
      busy: false,
      turn: 1,
    });
    expect(merged.steps.map((s) => [s.i, s.status])).toEqual([
      [0, "done"],
      [1, "done"],
    ]);
    expect(merged.busy).toBe(false);
  });
});

describe("isSettled", () => {
  it.each([
    "CAPTURED",
    "PARTIAL_CAPTURED",
    "RELEASED",
    "DENIED",
    "PAYMENT_FAILED",
  ] as const)("%s stops polling", (s) => expect(isSettled(s)).toBe(true));
  it.each(["HELD", "INSPECTING", "HUMAN_REVIEW", "APPROVAL_PENDING"] as const)(
    "%s keeps polling",
    (s) => expect(isSettled(s)).toBe(false),
  );
});

describe("isStale", () => {
  it("same object", () =>
    expect(isStale("2026-12-05T10:00Z", "2026-12-05T10:00Z")).toBe(false));
  it("id reused after demo reset", () =>
    expect(isStale("2026-12-05T10:00Z", "2026-12-05T12:00Z")).toBe(true));
  it("no stamp yet", () =>
    expect(isStale(null, "2026-12-05T12:00Z")).toBe(false));
});

describe("auditContinues", () => {
  const [first, second] = audit.entries;
  const have = { ...audit, entries: [first, second] };
  it("page starts with the last entry we hold (same hash)", () =>
    expect(auditContinues(have, { ...audit, entries: [second] })).toBe(true));
  it("first poll", () => expect(auditContinues(undefined, audit)).toBe(true));
  it("schema switched: our last entry is gone", () =>
    expect(auditContinues(have, { ...audit, entries: [] })).toBe(false));
  it("schema switched: same seq, different hash", () =>
    expect(
      auditContinues(have, {
        ...audit,
        entries: [{ ...second, hash: "f".repeat(64) }],
      }),
    ).toBe(false));
});

describe("shouldFollow", () => {
  const held = OrderView.parse(orderFixture);
  const denied = { ...held, order_id: "ORD-2000", state: "DENIED" as const };
  it("keeps a held order on screen when a new purchase is denied", () =>
    expect(shouldFollow(held, denied)).toBe(false));
  it("follows a denial when nothing is in flight", () =>
    expect(shouldFollow({ ...held, state: "CAPTURED" }, denied)).toBe(true));
  it("follows any non-denied order", () =>
    expect(shouldFollow(held, { ...denied, state: "APPROVAL_PENDING" })).toBe(
      true,
    ));
  it("follows when there is no current order", () =>
    expect(shouldFollow(undefined, denied)).toBe(true));
});
