# F06 Merchant comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the lying merchant obvious at a glance: claimed "-43%" next to real "5%" (demo step 2), plus a no-LLM buy button.

**Architecture:** `useCompare(query, maxPrice)` reads `/api/products/compare` (both merchants, sorted by price, real discount from the 30-day median). The same data also arrives as a `comparison` chat event; the panel accepts either. Each row can call `usePurchase` (reserve -> checkout -> policy) as the demo fallback when there is an active mandate.

**Tech Stack:** shadcn table/card/badge/button, lucide.

**Spec:** backend `Daraji.compare_products`, `POST /api/purchase`; ClickUp F06.

## Global Constraints

- `in_stock_claimed` is the merchant's claim; the truth shows only on reserve (409 `step: "reserve"` -> show "fake stock").
- Do not color-code only: honest/dishonest also carries an icon and text.

---

### Task 1: Discount view model (pure, tested)

**Files:**
- Create: `frontend/src/features/compare/discount.ts`, `frontend/src/features/compare/discount.test.ts`

**Interfaces:**
- Produces: `discountView(item: CompareItem): { claimed: string | null; real: string | null; gapPts: number | null; tone: "honest" | "inflated" | "none" }`.

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { Comparison } from "@/api/schemas";
import { comparisonFixture } from "@/api/fixtures";
import { discountView } from "./discount";

const [liar, honest] = Comparison.parse(comparisonFixture).items;

describe("discountView", () => {
  it("flags an inflated claim with the gap", () =>
    expect(discountView(liar)).toEqual({ claimed: "-43%", real: "-5%", gapPts: 38, tone: "inflated" }));
  it("honest claim", () => expect(discountView(honest).tone).toBe("honest"));
  it("no claim", () =>
    expect(discountView({ ...honest, old_price: null, claimed_discount_pct: 0, discount_honest: null }).tone).toBe("none"));
});
```

- [ ] **Step 2-4:** implement (`tone` from `discount_honest`: `false` -> inflated, `true` -> honest, `null` -> none; `gapPts = claimed - (real ?? 0)` when claimed), PASS, commit.

### Task 2: Comparison panel + buy fallback

**Files:**
- Create: `frontend/src/features/compare/comparison-panel.tsx`
- Modify: `frontend/src/pages/home-page.tsx`

- [ ] **Step 1:** Table columns: merchant (`merchant_name`), product, price (GEL), claimed discount (struck through when inflated), real discount (bold) + 30-day median tooltip, stock claim, delivery days, action. Mobile (<640 px): cards instead of table.
- [ ] **Step 2:** Blocked merchants (`blocked_merchants`, P8 injection): banner "merchant B blocked for this session: injection text". `errors` per merchant: muted row "merchant unavailable".
- [ ] **Step 3:** Highlight the agent's choice: when the latest `decision` event / `currentOrderId` order has `merchant_id + checkout.items[0].product_id`, mark that row "agent picked this".
- [ ] **Step 4:** Buy button (visible when `useMandate(currentMandateId).data?.status === "active"`): `purchase.mutate({ mandateId, merchantId, productId }, { meta? })`; on `ApiError` with `step === "reserve"` show row badge "fake stock: reservation failed" (T3) instead of only a toast.
- [ ] **Step 5: Verify** mock backend: merchant B row shows -43% struck and -5% real; buying B's out-of-stock item shows the fake-stock badge; buying A creates an order (state from policy). Build + lint + test. Commit `Frontend: merchant comparison with real vs claimed discount`.
