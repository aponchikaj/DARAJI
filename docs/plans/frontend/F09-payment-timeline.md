# F09 Payment + order status timeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The user sees the money is HELD, not paid, and follows the order through every state (demo step 3, Checkpoint A).

**Architecture:** `useOrder(currentOrderId)` polls every 2 s until settled. A pure `timeline(order)` builds the step list from `order.history` (real transitions with timestamps) plus the expected next steps on the happy path. PAYMENT_CREATED shows the TBC button (`approval_url`, new tab). After TBC the browser lands on `/?order=<id>` (via backend `/ui/return`): the app reads the param and selects that order.

**Tech Stack:** react-router `useSearchParams`, shadcn card/progress/badge/button.

**Spec:** `CLAUDE.md` order states table; backend `orchestrator/state.py` `TRANSITIONS`, `app.py` `/ui/return`; ClickUp F09; findings G8.

## Global Constraints

- Show TBC status (`tbc_status`), held amount (`total`), `confirmed_amount`, returned amount (`total - confirmed_amount`), `result_code` on decline (T5).
- State labels from `S.state.*` (F02).

---

### Task 1: `timeline()` (pure, tested)

**Files:**
- Create: `frontend/src/features/order/timeline.ts`, `frontend/src/features/order/timeline.test.ts`

**Interfaces:**
- Produces: `type TimelineStep = { state: OrderState; status: "done" | "current" | "next" | "failed"; at?: string; reason?: string }`; `timeline(order: OrderView): TimelineStep[]`; `moneyView(order): { held: number; captured: number | null; returned: number | null }`.

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { OrderView } from "@/api/schemas";
import { orderFixture } from "@/api/fixtures";
import { moneyView, timeline } from "./timeline";

const held = OrderView.parse(orderFixture);

describe("timeline", () => {
  it("history steps are done, current state is current, happy path follows", () => {
    const t = timeline(held);
    expect(t.map((s) => [s.state, s.status])).toEqual([
      ["CHECKOUT_READY", "done"],
      ["APPROVAL_PENDING", "done"],
      ["PAYMENT_CREATED", "done"],
      ["HELD", "current"],
      ["INSPECTING", "next"],
      ["CAPTURED", "next"],
    ]);
  });
  it("PAYMENT_FAILED is a failed end", () => {
    const failed = { ...held, state: "PAYMENT_FAILED" as const, result_code: "decline_not_sufficient_funds",
      history: [...held.history.slice(0, 2), { from: "PAYMENT_CREATED" as const, to: "PAYMENT_FAILED" as const, at: "x", reason: "Failed" }] };
    expect(timeline(failed).at(-1)).toMatchObject({ state: "PAYMENT_FAILED", status: "failed" });
  });
  it("partial capture returns the difference", () => {
    expect(moneyView({ ...held, state: "PARTIAL_CAPTURED", confirmed_amount: 160.65 })).toEqual({ held: 189, captured: 160.65, returned: 28.35 });
  });
});
```

- [ ] **Step 2-4:** implement: first step = `history[0].from` (or `order.state` when empty); each `history` entry adds `to` as done; last becomes `current` (or `failed` for PAYMENT_FAILED/DENIED; terminal CAPTURED/PARTIAL_CAPTURED/RELEASED are `done`); append the happy-path remainder from `["PAYMENT_CREATED","HELD","INSPECTING","CAPTURED"]` after the current state as `next`. Round money to 2 decimals. PASS, commit.

### Task 2: `OrderStatus` card + `?order=` pickup

**Files:**
- Create: `frontend/src/features/order/order-status.tsx`, `frontend/src/features/order/use-order-from-url.ts`
- Modify: `frontend/src/pages/home-page.tsx`

- [ ] **Step 1:** `useOrderFromUrl()`: on mount read `searchParams.get("order")`; if present `setOrder(id)` and remove the param (`setSearchParams({}, { replace: true })`).
- [ ] **Step 2:** `OrderStatus`: vertical stepper from `timeline(order)` (mobile) / horizontal (>=768 px), `aria-current="step"` on current; under it money row (held / captured / returned) and `tbc_status` badge.
- [ ] **Step 3:** PAYMENT_CREATED: primary link button "confirm the hold on TBC" -> `order.approval_url` (`target="_blank" rel="noopener"`), plus "I confirmed" -> `useRefreshPayment` (do not wait for the 5 s backend poll).
- [ ] **Step 4:** HELD: big "money is held, not paid" message with `held_at` and the 24 h auto-capture / 7 d release rule; PAYMENT_FAILED: `result_code` mapped to Georgian (`decline_not_sufficient_funds` -> "ბარათზე არ არის საკმარისი თანხა", unknown -> code itself); `order.warning` -> destructive alert "flagged for human console".
- [ ] **Step 5: Verify** emulator: T1 approve on TBC page -> redirected to `/?order=ORD-…` -> HELD with WaitingConfirm; T5: click "decline" on the emulator page -> PAYMENT_FAILED with the code. Build + lint + test. Commit `Frontend: order timeline with TBC hold`.
