# F13 Demo controls Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the pitch repeatably: reset, deliver, fast-forward the 24 h / 7 d timers (T11/T12), prefilled prompts.

**Architecture:** A toolbar toggled by `useUi.demoToolbarOpen` (keyboard `Shift+D` and a small header button). Buttons call existing hooks: `useDemoReset`, `useDemoDeliver({ orderId, damaged })`, `useFastForward({ orderId, timer: "auto_capture" | "hold_expiry" })`. Scenario prompts fill the chat textarea (F05).

**Tech Stack:** shadcn button/separator/tooltip, sonner.

**Spec:** backend `app.py` `/api/demo/*`, `Daraji.fast_forward` (HELD only; `auto_capture` needs delivery), `demo_reset` (403 when `DEMO_RESET_ENABLED=false`); ClickUp F13.

## Global Constraints

- Reset is destructive for the demo view only (old data stays in the old schema). Still ask for a confirm click.
- Buttons disable with a tooltip reason when the current order is not in the needed state (no request that is sure to fail).

---

### Task 1: Availability rules (pure, tested)

**Files:**
- Create: `frontend/src/features/demo/availability.ts`, `frontend/src/features/demo/availability.test.ts`

**Interfaces:**
- Produces: `demoActions(order: OrderView | undefined): { deliver: boolean; deliverDamaged: boolean; autoCapture: boolean; holdExpiry: boolean }`.

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { OrderView } from "@/api/schemas";
import { orderFixture } from "@/api/fixtures";
import { demoActions } from "./availability";

const held = OrderView.parse(orderFixture);

describe("demoActions", () => {
  it("HELD, not delivered: deliver + 7d expiry, no auto capture", () =>
    expect(demoActions(held)).toEqual({ deliver: true, deliverDamaged: true, autoCapture: false, holdExpiry: true }));
  it("HELD, delivered: auto capture, no deliver", () =>
    expect(demoActions({ ...held, delivered_at: "2026-12-05T11:00:00Z" })).toMatchObject({ deliver: false, autoCapture: true }));
  it("nothing outside HELD", () =>
    expect(Object.values(demoActions({ ...held, state: "CAPTURED" })).some(Boolean)).toBe(false));
});
```

Rules (checked in `service.py` `fast_forward`): both timers need HELD; `auto_capture` needs `delivered_at`, `hold_expiry` needs it empty.

- [ ] **Step 2-4:** implement, PASS, commit.

### Task 2: Toolbar

**Files:**
- Create: `frontend/src/features/demo/demo-toolbar.tsx`, `frontend/src/features/demo/scenarios.ts`
- Modify: `frontend/src/app/layout.tsx`, `frontend/src/features/chat/chat-panel.tsx` (accept a `prefill` from the store)

- [ ] **Step 1:** Toolbar (fixed bottom on mobile, header row on desktop): current order id, "deliver", "deliver damaged", "+24 h (auto capture)", "+7 d (release)", "reset demo" (confirm popover). Success toasts in Georgian.
- [ ] **Step 2:** `scenarios.ts`: 3-4 prompts for the demo story (liar merchant, honest merchant over limit, cracked item), each with a Georgian text; clicking fills the chat input.
- [ ] **Step 3:** `Shift+D` toggles (ignore when focus is in an input).
- [ ] **Step 4: Verify** T11: HELD + delivered -> "+24 h" -> CAPTURED; T12: HELD -> "+7 d" -> RELEASED; reset -> empty orders list, new chat session, audit shows `demo_reset`. Build + lint + test. Commit `Frontend: demo toolbar`.
