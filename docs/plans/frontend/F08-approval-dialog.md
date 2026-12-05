# F08 Approval dialog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Human approval for NEEDS_APPROVAL orders (T2: over auto-approve limit, T4: discount claim off). Never cut.

**Architecture:** When `useOrder(currentOrderId).data.state === "APPROVAL_PENDING"` the dialog opens. Approve -> `useApprove` (`POST /api/orders/{id}/approve`, state -> PAYMENT_CREATED with `approval_url`); Reject -> `useDeny` (`POST /api/orders/{id}/deny`, state -> DENIED). There is no `/reject` route (finding G1).

**Tech Stack:** shadcn dialog/button, `PolicyPanel`/`OutcomeBadge` from F07.

**Spec:** backend `Daraji.human_approve/human_deny`; ClickUp F08.

## Global Constraints

- Escape / outside click closes without acting; the order stays APPROVAL_PENDING and a "review pending approval" button reopens it.
- The checkout reservation can expire while waiting: backend answers 4xx with a Georgian message ("დაჯავშნის ვადა გავიდა..."); show it inside the dialog, not only as a toast.

---

### Task 1: Dialog

**Files:**
- Create: `frontend/src/features/approval/approval-dialog.tsx`
- Modify: `frontend/src/pages/home-page.tsx`

**Interfaces:**
- Consumes: `useOrder`, `useApprove`, `useDeny`, `policyRows`/`PolicyPanel`, `useUi((s) => s.currentOrderId)`.
- Produces: `<ApprovalDialog orderId />`.

- [ ] **Step 1:** Open state: `const pending = order?.state === "APPROVAL_PENDING"`; local `dismissed` flag reset when `order_id` changes; `open = pending && !dismissed`.
- [ ] **Step 2:** Content: item name + merchant + total (GEL), delivery date, the failed rules only (`order.decision.rules.filter(r => !r.ok)`) with `reason_ka`, then a collapsed full `PolicyPanel`.
- [ ] **Step 3:** Buttons: "approve" (primary) and "reject" (outline). Both disabled while either mutation is pending; spinner on the clicked one. Errors: `approve.error?.message` in an `Alert` inside the dialog. Create both with `useApprove({ silent: true })` / `useDeny({ silent: true })` so the global toast stays off and the message shows only in the dialog.
- [ ] **Step 4:** After approve: the dialog closes by itself (state leaves APPROVAL_PENDING); F09 timeline shows PAYMENT_CREATED with the TBC button.
- [ ] **Step 5: Verify** T2: buy a 179 GEL item with `auto_approve_limit` 150 -> dialog with P9; approve -> PAYMENT_CREATED; repeat and reject -> DENIED, audit shows `human` actor. Keyboard: Tab cycles inside, Escape closes. Build + lint + test. Commit `Frontend: approval dialog for NEEDS_APPROVAL`.
