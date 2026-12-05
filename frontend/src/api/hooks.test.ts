import { describe, expect, it } from "vitest";

import { auditFixture, stepsFixture } from "./fixtures";
import { isSettled, mergeAudit, mergeSteps } from "./hooks";
import { AuditPage, StepsPage } from "./schemas";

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
