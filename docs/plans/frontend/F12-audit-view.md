# F12 Audit log view (/audit) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One screen with the whole story and proof it was not edited: every agent tool call, policy decision, TBC call, verdict and human action, with the hash chain status (demo step 6). Never cut.

**Architecture:** `useAudit(orderId?)` polls every 2 s with `after_seq` and appends (`mergeAudit`). `chain_ok` / `broken_at` come with every page (incremental check). The "verify whole chain" button calls `useVerifyAudit()` = `GET /api/audit?full=true` (finding G2: there is no `/api/audit/verify`).

**Tech Stack:** shadcn table/badge/button/input, `Collapsible`-style row expand (button + `aria-expanded`).

**Spec:** backend `audit/log.py` (`entries`, `verify_chain`), `app.py` `/api/audit`; `docs/DATABASE.md` audit section; ClickUp F12.

## Global Constraints

- Read only: there is no edit/delete path anywhere (the table is append-only in Postgres).
- After demo reset seq restarts in a new schema: `useDemoReset` already clears the audit cache.

---

### Task 1: Row view model (pure, tested)

**Files:**
- Create: `frontend/src/features/audit/audit-row.ts`, `frontend/src/features/audit/audit-row.test.ts`

**Interfaces:**
- Produces: `type ActorKind = "agent" | "policy" | "payments" | "inspector" | "human" | "merchant" | "system"`; `actorKind(actor: string): ActorKind` (`shopper` -> agent, `policy` -> policy, `payments`/`tbc` -> payments, `inspector` -> inspector, `human` -> human, `merchant_*` -> merchant, else system); `shortHash(h: string): string` (first 8 + "…"); `filterEntries(entries, { orderId?, actor? })`.

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { AuditPage } from "@/api/schemas";
import { auditFixture } from "@/api/fixtures";
import { actorKind, filterEntries, shortHash } from "./audit-row";

const { entries } = AuditPage.parse(auditFixture);

describe("audit rows", () => {
  it.each([["shopper", "agent"], ["merchant_b", "merchant"], ["orchestrator", "system"], ["human", "human"]])("%s -> %s", (a, k) =>
    expect(actorKind(a)).toBe(k));
  it("short hash", () => expect(shortHash("a".repeat(64))).toBe("aaaaaaaa…"));
  it("filters by order and actor kind", () => {
    expect(filterEntries(entries, { orderId: "ORD-1001" }).map((e) => e.seq)).toEqual([2]);
    expect(filterEntries(entries, { actor: "human" }).map((e) => e.seq)).toEqual([1]);
  });
});
```

Actors used by the backend (checked): `shopper`, `policy`, `payments`, `inspector`, `human`, `orchestrator`, merchant ids (`merchant_a`, `merchant_b`).

- [ ] **Step 2-4:** implement, PASS, commit.

### Task 2: Audit page

**Files:**
- Modify: `frontend/src/pages/audit-page.tsx`
- Create: `frontend/src/features/audit/chain-badge.tsx`, `frontend/src/features/audit/audit-table.tsx`

- [ ] **Step 1:** Top bar: `ChainBadge` ("chain intact" green shield / "broken at #N" red), "verify whole chain" button (`useVerifyAudit`, shows checked count + time), filters: order id input (prefilled from `currentOrderId`, `?order=` param), actor kind select.
- [ ] **Step 2:** Table columns: `#seq`, time (local `HH:mm:ss`), actor kind badge (icon + text), action, order id (link sets `currentOrderId`), hash (`shortHash`, tooltip full `hash` and `prev_hash`). Row expand shows `detail` as formatted JSON in a `<pre>`.
- [ ] **Step 3:** New rows since last render get a subtle highlight (F14 adds motion); keep newest at the bottom with "jump to latest".
- [ ] **Step 4:** Mobile: card list instead of table.
- [ ] **Step 5: Verify** run T1 end to end, then `/audit?order=<id>`: every step in seq order (tool calls, decision, TBC create, callback/poll, verdict, capture); verify button -> intact. Build + lint + test. Commit `Frontend: audit log view with hash chain check`.
