# F07 Policy panel P1-P10 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the deterministic guard deciding, rule by rule, independent of the LLM. Never cut.

**Architecture:** `order.decision` (`Decision`: `outcome`, `failed_rules`, `reasons_ka`, `rules: RuleResult[]`) from `useOrder(currentOrderId)`. A pure function turns it into 10 rows in fixed P1-P10 order, filling rules the gateway did not report as "not checked". The panel lives in the side column of HomePage and in the F08 dialog.

**Tech Stack:** shadcn card/badge/tooltip, lucide (`ShieldCheck`, `ShieldAlert`, `ShieldX`, `CircleDashed`).

**Spec:** `CLAUDE.md` policy rules table; backend `policy/gateway.py`, `policy/rules.py`; ClickUp F07.

## Global Constraints

- State = icon + text + color token (never color only).
- Rule names in Georgian from `S.rule.P1..P10` (F02).

---

### Task 1: `policyRows` (pure, tested)

**Files:**
- Create: `frontend/src/features/policy/policy-rows.ts`, `frontend/src/features/policy/policy-rows.test.ts`

**Interfaces:**
- Produces: `type RowStatus = "pass" | "deny" | "approval" | "unchecked"`; `policyRows(decision: Decision | null): { code: string; status: RowStatus; reason: string }[]` (always 10 rows, P1..P10).

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { OrderView } from "@/api/schemas";
import { orderFixture } from "@/api/fixtures";
import { policyRows } from "./policy-rows";

const decision = OrderView.parse(orderFixture).decision!;

describe("policyRows", () => {
  it("always returns P1..P10 in order", () =>
    expect(policyRows(decision).map((r) => r.code)).toEqual(["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10"]));
  it("failed NEEDS_APPROVAL rule -> approval with reason", () =>
    expect(policyRows(decision).find((r) => r.code === "P9")).toMatchObject({ status: "approval", reason: "ლიმიტს აღემატება" }));
  it("failed DENY rule -> deny", () => {
    const d = { ...decision, rules: [{ code: "P8", ok: false, on_fail: "DENY" as const, reason_ka: "ინექცია" }] };
    expect(policyRows(d).find((r) => r.code === "P8")?.status).toBe("deny");
  });
  it("missing rule -> unchecked; null decision -> all unchecked", () => {
    expect(policyRows(decision).find((r) => r.code === "P4")?.status).toBe("unchecked");
    expect(policyRows(null).every((r) => r.status === "unchecked")).toBe(true);
  });
});
```

- [ ] **Step 2-4:** implement with `RULE_CODES` from `@/api/schemas` (`ok` -> pass; `!ok && on_fail === "DENY"` -> deny; else approval), PASS, commit.

### Task 2: `PolicyPanel`

**Files:**
- Create: `frontend/src/features/policy/policy-panel.tsx`, `frontend/src/features/policy/outcome-badge.tsx`

**Interfaces:**
- Produces: `<PolicyPanel decision={Decision | null} />`, `<OutcomeBadge outcome={Outcome} />` (reused by F05 event card and F08).

- [ ] **Step 1:** Header: `OutcomeBadge` (ALLOW green/check, NEEDS_APPROVAL amber/hand, DENY red/x) + "the LLM cannot override this" caption.
- [ ] **Step 2:** List of 10 rows: icon, `P#`, rule name, reason (`<Ka>` when Georgian). P6 reason already carries the real number from the backend; show it bold.
- [ ] **Step 3:** Empty state (no order yet): all rows dashed "waiting for a checkout".
- [ ] **Step 4:** Motion hook point: give the list `data-policy-list`; F14 adds the stagger.
- [ ] **Step 5: Verify** T2 (price > 150) -> P9 amber; T4 (merchant B fake discount) -> P6 amber with real %; T3 (injection) -> P8 red. Build + lint + test. Commit `Frontend: policy panel P1-P10`.
