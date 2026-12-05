# AI-73 Zod schema sync and live contract test Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every new backend field of epic E7 is validated by a Zod schema at the boundary, covered by fixtures and by the live contract test against a running backend.

**Architecture:** `frontend/src/api/schemas.ts` holds one Zod schema per backend response (`Health`, `ChatReply`, `OrderView`, ...; `capped(MAX_TEXT.*)` on text that reaches the DOM). `endpoints.ts` (`api.*`) wraps `request(path, schema, init)` from `client.ts`; `hooks.ts` has the Query hooks; `fixtures.ts` holds sample payloads used by `contracts.test.ts` / `schemas.test.ts`; `live.test.ts` runs against a real backend when `LIVE_API=1` (`describe.skipIf(!live)`), walking mandate -> purchase -> orders -> audit -> bundle with each response parsed. This task adds the schemas produced by AI-64, 65, 68, 69, 70, 71, 72 (and A08's `ProductResearch` when AI-81 lands) if their own tasks have not already added them, and extends fixtures and the live test. Several tasks edit `schemas.ts`: whoever lands second reconciles; this task is the final check that nothing is missing.

**Tech Stack:** Zod 4, vitest 5 (`tsconfig.test.json` type-checks tests inside `npm run build`), TanStack Query.

**Spec:** tasks.json AI-73 (depends AI-69, AI-71). Frontend plan `docs/plans/frontend/README.md` section 2 (API map).

## Global Constraints

- Calls go through `src/api` only; no `fetch` in components; no Supabase client; no secrets in the bundle.
- A schema must fail on an unknown enum value (`error_kind`, `role`) and tolerate additive unknown keys (Zod default strips them): do not use `.strict()` on backend responses.
- Optional new fields use `.nullish()` / `.optional()` so the UI still works against an older backend during the demo.
- ka + en keys unchanged here (no UI); `npm run build`, `npm run lint`, `npm test` green; the live test passes against `LLM_PROVIDER=mock`.

## Files

- Modify: `frontend/src/api/schemas.ts`, `endpoints.ts`, `hooks.ts`, `fixtures.ts`, `contracts.test.ts`, `schemas.test.ts`, `live.test.ts`
- Read: `backend/src/daraji_backend/orchestrator/app.py` (route bodies are the source of truth)

## Interfaces

Schemas that must exist after this task (name -> source route):

| Schema | Route | New fields |
| --- | --- | --- |
| `Health` | GET `/api/health` | `llm_status`, `admin_open`, `payments_enabled` |
| `ChatReply` | POST `/api/chat` | `error_kind`, `retryable`, `provider`, `model` |
| `ChatHistory` | GET `/api/chat/{id}` | `turns[]` |
| `OrderCost` | GET `/api/orders/{id}/cost` | `calls, tokens_in, tokens_out, cost_usd` |
| `SessionCost` | GET `/api/chat/{id}/cost` | same + `session_id` |
| `LlmUsage` | GET `/api/llm/usage` | `rows[], totals` |
| `Inspection` | GET `/api/orders/{id}/inspection` | `samples, agreement, degraded, provider` |
| `ProductDetail`, `PromoDetail` | GET `/api/products/...` | typed fields |
| `ProductResearch` | GET `/api/products/research` | A08 |

---

### Task 1: Failing contract tests for the new fixtures

- [ ] **Step 1: add to `frontend/src/api/contracts.test.ts`**

```ts
import { describe, expect, it } from "vitest";
import {
  ChatHistory, ChatReply, Health, Inspection, LlmUsage, OrderCost, ProductDetail, PromoDetail, SessionCost,
} from "./schemas";
import {
  chatHistoryFixture, chatReplyErrorFixture, healthFixture, inspectionFixture, llmUsageFixture, orderCostFixture,
  productDetailFixture, promoDetailFixture, sessionCostFixture,
} from "./fixtures";

describe("E7 contracts", () => {
  it("parses every new fixture", () => {
    Health.parse(healthFixture); ChatHistory.parse(chatHistoryFixture); OrderCost.parse(orderCostFixture);
    SessionCost.parse(sessionCostFixture); LlmUsage.parse(llmUsageFixture); Inspection.parse(inspectionFixture);
    ProductDetail.parse(productDetailFixture); PromoDetail.parse(promoDetailFixture);
    const err = ChatReply.parse(chatReplyErrorFixture);
    expect(err.error_kind).toBe("unavailable");
    expect(err.retryable).toBe(true);
  });
  it("health works against an old backend without llm_status", () => {
    const { llm_status: _drop, admin_open: _drop2, ...old } = healthFixture;
    expect(Health.parse(old).llm_status).toBeUndefined();
  });
  it("rejects unknown enum values", () => {
    expect(() => ChatReply.parse({ ...chatReplyErrorFixture, error_kind: "boom" })).toThrow();
    expect(() => ChatHistory.parse({ ...chatHistoryFixture, turns: [{ turn: 1, role: "system", text: "x", events: [] }] })).toThrow();
  });
  it("inspection with no verdict parses", () => {
    expect(Inspection.parse({ ...inspectionFixture, verdict: null, samples: null, agreement: null }).verdict).toBeNull();
  });
});
```

- [ ] **Step 2:** `cd frontend && npm test -- contracts 2>&1 | tail -n 15` -> FAIL (missing fixtures/schemas).

### Task 2: Add the schemas and fixtures

- [ ] **Step 1: `schemas.ts`** (skip any that AI-64/68/69/70/71/72 already added; compare field by field with the route bodies in `app.py`)

```ts
export const ErrorKind = z.enum(["unavailable", "refused", "truncated", "invalid", "auth"]);
export const LlmStatus = z.object({
  primary: z.string().nullable(), backup: z.string().nullable(), breaker_open: z.boolean(),
  last_provider: z.string().nullable(), fallbacks: z.number().int(),
});
// Health: add  llm_status: LlmStatus.optional(), admin_open: z.boolean().optional()
// ChatReply: add error_kind: ErrorKind.nullish(), retryable: z.boolean().nullish()

export const OrderCost = z.object({
  order_id: z.string(), calls: z.number().int(), tokens_in: z.number().int(), tokens_out: z.number().int(), cost_usd: z.number(),
});
export const SessionCost = OrderCost.omit({ order_id: true }).extend({ session_id: z.string() });
export const LlmUsageRow = z.object({
  provider: z.string(), model: z.string(), purpose: z.string(), calls: z.number().int(), ok_calls: z.number().int(),
  tokens_in: z.number().int(), tokens_out: z.number().int(), cost_usd: z.number(), cost_known: z.boolean(),
  fallback_rate: z.number(), error_rate: z.number(), p95_ms: z.number(),
});
export const LlmUsage = z.object({
  since: z.string(), rows: z.array(LlmUsageRow),
  totals: z.object({ calls: z.number().int(), cost_usd: z.number(), fallback_rate: z.number() }),
});
export const Inspection = z.object({
  order_id: z.string(), verdict: Verdict.nullable(), samples: z.number().int().nullable(), agreement: z.string().nullable(),
  degraded: z.boolean(), provider: z.string().nullable(), model: z.string().nullable(), prompt_sha: z.string().nullable(),
  at: z.string().nullable(),
});
export const ProductDetail = z.object({
  merchant_id: z.string(), product_id: z.string(), quarantined: z.boolean(), name: capped(MAX_TEXT.short).nullable(),
  model: z.string().nullable(), color: z.string().nullable(), category: z.string().nullable(), price: z.number(),
  old_price: z.number().nullish(), claimed_discount_pct: z.number(), real_discount_pct: z.number().nullable(),
  discount_honest: z.boolean().nullable(), in_stock_claimed: z.boolean().nullish(), delivery_days: z.number().nullish(),
  promo_id: z.string().nullish(),
});
export const PromoDetail = z.object({
  merchant_id: z.string(), promo_id: z.string(), cashback_percent: z.number().nullable(), min_amount: z.number().nullable(),
  eligible_cards: z.array(z.string()), excluded_categories: z.array(z.string()), valid_until: z.string().nullable(),
  text_available: z.boolean(),
});
```

(`ChatHistory` as defined in the AI-68 plan.) Export inferred types for each.
- [ ] **Step 2: `fixtures.ts`** add the nine fixtures named in the test with values copied from a real response (`curl -s localhost:8000/api/...` against the mock-LLM backend and paste, trimming ids), e.g. `healthFixture = { status: "ok", ok: true, payment_mode: "emulator", tbc_base_url: "http://localhost:8200", llm: "gemini", llm_fallback: "groq", payments_enabled: true, admin_open: true, llm_status: { primary: "gemini", backup: "groq", breaker_open: false, last_provider: "gemini", fallbacks: 0 }, audit_chain_ok: true, audit_broken_at: null }` and `chatReplyErrorFixture = { reply: "აგენტი დროებით მიუწვდომელია: ...", events: [], error: true, error_kind: "unavailable", retryable: true }`.
- [ ] **Step 3: `endpoints.ts` + `hooks.ts`**: `orderCost(id)`, `sessionCost(id)`, `llmUsage(since?)`, `inspection(id)`, `chatHistory(id)`, `productDetail`, `promoDetail`, each using the schema above (skip duplicates).
- [ ] **Step 4:** `npm test -- contracts schemas 2>&1 | tail -n 10` -> PASS. Commit `git -c commit.gpgsign=false commit -m "Frontend: Zod schemas and fixtures for the AI endpoints (AI-73)"`.

### Task 3: Extend the live contract test

- [ ] **Step 1: add to `frontend/src/api/live.test.ts`** inside the existing `describe.skipIf(!live)` block, after the purchase flow has an `order`:

```ts
  it("health carries llm_status and admin_open", async () => {
    const h = await api.health();
    expect(h.llm_status).toBeDefined();
    expect(typeof h.admin_open).toBe("boolean");
  });

  it("order cost and inspection parse (no verdict before photos)", async () => {
    const orders = await api.orders();
    const id = orders[0].order_id;
    const cost = await api.orderCost(id);
    expect(cost.order_id).toBe(id);
    expect(cost.calls).toBeGreaterThanOrEqual(0);
    const insp = await api.inspection(id);
    expect(insp.order_id).toBe(id);
    expect(insp.degraded).toBe(false);
  });

  it("llm usage parses and chat routes are 503 in mock mode", async () => {
    const usage = await api.llmUsage();
    expect(usage.totals.calls).toBeGreaterThanOrEqual(0);
    await expect(api.chatHistory("live-test")).rejects.toMatchObject({ status: 503 });
    expect((await api.sessionCost("live-test")).calls).toBe(0);
  });
```

(`api.orderCost` wraps the existing `/orders/{id}/cost` route; add it to `endpoints.ts` if missing.)
- [ ] **Step 2: run live.** Terminal 1: `cd backend && LLM_PROVIDER=mock ./run.sh`. Terminal 2: `cd frontend && LIVE_API=1 VITE_API_BASE_URL=http://localhost:8000/api npm test -- live 2>&1 | tail -n 25`. Expected: all pass; any Zod error names the exact path to fix in `schemas.ts` or the route.
- [ ] **Step 3:** `npm run build && npm run lint && npm test 2>&1 | tail -n 15` (offline run skips the live block). Commit `Frontend: live contract test covers health, cost, inspection, usage (AI-73)`.

## Acceptance

- Build, lint, vitest pass offline; live test passes against a running mock-LLM backend.
- A renamed backend field breaks the live test with a precise Zod path.

## Risks

- `cost_usd` etc. are floats: use `z.number()` not `z.number().int()`.
- The live test needs `orders[0]` to exist: it runs after the purchase test in the same file; keep the order of `it` blocks.
- `/api/orders/{id}/cost` is an existing route: if a Zod schema for it already exists under another name, reuse it instead of adding `OrderCost`.

## Owner notes

Frontend P0, Lazare. Do it last in the P0 chain (AI-64, 69, 71 first) and re-run the live test once more after the final backend merge.
