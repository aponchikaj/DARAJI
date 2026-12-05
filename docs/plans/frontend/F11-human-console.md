# F11 Human review console (/review) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Human oversight required by the brief: a queue of orders that need a person, the evidence, and full / partial / release actions that still go through the Policy engine. Never cut.

**Architecture:** No queue endpoint exists (finding G3). `useOrders()` (3 s poll) filtered client-side into three groups: HUMAN_REVIEW (decide money), APPROVAL_PENDING (approve/deny, reuses F08 content), flagged (`warning != null`: TBC completion/cancel failed, needs a retry or manual check). Detail pane loads `useBundle(orderId)` (signatures verified server-side by `verify_bundle`). Actions: `useHumanDecision({ orderId, action, amount })`; audit actor is `human`.

**Tech Stack:** shadcn tabs/table/card/dialog/input/badge.

**Spec:** backend `Daraji.human_decision`, `evidence_bundle`, `ap2/bundle.py`; ClickUp F11.

## Global Constraints

- Partial amount: `0 < amount < order.total` (backend rejects otherwise with a Georgian message: show it inline).
- Every money action asks for confirmation (dialog with the amount).

---

### Task 1: `reviewQueue(orders)` (pure, tested)

**Files:**
- Create: `frontend/src/features/review/queue.ts`, `frontend/src/features/review/queue.test.ts`

**Interfaces:**
- Produces: `reviewQueue(orders: OrderView[]): { review: OrderView[]; approvals: OrderView[]; flagged: OrderView[]; count: number }` (each newest `updated_at` first; an order appears in one group, priority review > flagged > approvals).

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { OrderView } from "@/api/schemas";
import { orderFixture } from "@/api/fixtures";
import { reviewQueue } from "./queue";

const o = (id: string, state: OrderView["state"], extra: Partial<OrderView> = {}) =>
  ({ ...OrderView.parse(orderFixture), order_id: id, state, ...extra });

describe("reviewQueue", () => {
  it("groups by need", () => {
    const q = reviewQueue([o("1", "HUMAN_REVIEW"), o("2", "APPROVAL_PENDING"), o("3", "HELD", { warning: "TBC 502" }), o("4", "CAPTURED")]);
    expect([q.review, q.approvals, q.flagged].map((g) => g.map((x) => x.order_id))).toEqual([["1"], ["2"], ["3"]]);
    expect(q.count).toBe(3);
  });
  it("review wins over flagged", () => {
    const q = reviewQueue([o("1", "HUMAN_REVIEW", { warning: "x" })]);
    expect(q.flagged).toHaveLength(0);
  });
});
```

- [ ] **Step 2-4:** implement, PASS, commit.

### Task 2: Console page

**Files:**
- Modify: `frontend/src/pages/review-page.tsx`
- Create: `frontend/src/features/review/review-detail.tsx`, `frontend/src/features/review/decision-buttons.tsx`
- Modify: `frontend/src/app/layout.tsx` (nav badge with `count`)

- [ ] **Step 1:** Left: tabs (review / approvals / flagged) with counts; list rows: order id, item, total, state badge, fraud signal chips, age. Right (or below on mobile): `ReviewDetail` for the selected order.
- [ ] **Step 2:** `ReviewDetail`: verdict (reuse `VerdictCard` from F10), photos SHA-256 list, fraud signals, mandate terms (`useMandate(order.mandate_id)`), checkout items, amounts from `bundle.amounts`, `bundle.verification.ok` badge ("signatures verified" / list `problems`), last 10 audit entries from `bundle.audit`.
- [ ] **Step 3:** `DecisionButtons` (HUMAN_REVIEW only): "pay merchant in full" (`capture_full`), "partial" (number input, default `pending_offer ?? round(total * 0.85, 2)`), "release to buyer" (`release`); each opens a confirm dialog; `useHumanDecision({ silent: true })` with inline error.
- [ ] **Step 4:** Approvals tab reuses the F08 dialog body; flagged tab shows `warning` and a "re-check TBC" button (`useRefreshPayment`).
- [ ] **Step 5:** Empty state per tab: "nothing needs a human right now".
- [ ] **Step 6: Verify** T9: duplicate photo -> HUMAN_REVIEW appears in the queue within 3 s -> release -> RELEASED, audit shows actor `human`. Build + lint + test. Commit `Frontend: human review console`.
