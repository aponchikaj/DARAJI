# AI-44 verify_bundle checks closed mandates; UI "Verify evidence" button Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show judges that the AP2 evidence chain is independently checkable: `verify_bundle` also proves the closed checkout and payment mandates sit inside the open mandate (amount, currency, category, delivery window), returns a per-link result list, and the human console has a "Verify evidence" button that shows green or red per link with a clear reason (a tampered amount fails with its numbers).

**Architecture:** `backend/src/daraji_backend/ap2/bundle.py:verify_bundle(bundle)` already re-verifies every signature (`mandates.verify(..., verify_exp=False)`), the hash links (`checkout_hash`, `open_mandate_hash`), payment amount and payee against the signed checkout, `checkout total <= open mandate max_amount`, receipts tied to the payment mandate and TBC `payId`, and audit order. Its result today is `{"ok", "problems", ["warnings"]}`, and `tests/scenarios/test_scenarios.py` (T1) asserts `bundle["verification"] == {"ok": True, "problems": []}` exactly, so the response shape of `GET /api/orders/{order_id}/bundle` must not change. Design: `verify_bundle(bundle, detailed: bool = False)`; internally every step goes through `rec(check_id, ok, problem_text)` which appends to a `checks` list and, when failing, to `problems` using the same legacy strings. With `detailed=True` the result also carries `checks: [{id, ok, detail}]`. New endpoint `GET /api/orders/{order_id}/verify` in `orchestrator/app.py` returns `verify_bundle(service.evidence_bundle(order_id), detailed=True)`. New in-mandate checks (all read from the open mandate JWT claims, which are `MandateTerms` serialized in `mandates.sign_open_mandate`): `within_max_amount` (checkout total and payment amount `<= max_amount`), `within_categories` (every checkout item category in `categories`; the mismatching value is not echoed), `within_currency`, `within_deadline` (`checkout.delivery_by <= deadline`, ISO dates), `within_window` (checkout `iat <= open mandate exp`). Claims missing from legacy tokens skip their check and add a warning instead of failing. Frontend: `Detail` in `frontend/src/pages/review-page.tsx` already shows a signatures badge from `/bundle` (the console is `features/review` and `pages/review-page.tsx`; the task text says `features/console`, which does not exist); a new `EvidenceVerify` component renders the button and the check list.

**Tech Stack:** Python (pyjwt via `ap2/mandates.py`), FastAPI, pytest with harness `h`, React + TanStack Query + Zod + shadcn Button/Badge/Skeleton, vitest.

**Spec:** `TASKS.md` AI-44; research doc section 5 (recommendation: closed mandates inside the open mandate, "Verify evidence" button with green checks). `ap2-conformance.md` row "Evidence bundle verification" to update. Depends on AI-41 (done: `jti`, `mode`).

## Global Constraints

- Read-only: verification never consumes a `jti` (`consume_payment_mandate` stays only in `create_hold`) and writes no audit row on click.
- Existing `/bundle` response shape unchanged (T1 equality assertion). New field names only in the new endpoint.
- No merchant string in a check `detail`: ids, numbers and fixed text only.
- `contracts.py` unchanged. No secrets in responses (bundle holds JWTs already; that is existing behaviour).
- Frontend: shadcn first, Tailwind tokens, Zod at the boundary (new `VerifyResult` schema), i18n `ka.ts` and `en.ts` same keys, `npm run build` and `npm run lint`, backend text rendered with `<Ka>`.

## Interfaces

- Produces: `verify_bundle(bundle: dict, detailed: bool = False) -> dict` (`checks: list[{"id": str, "ok": bool, "detail": str}]` when detailed); stable check ids: `open_mandate_sig, checkout_sig, checkout_mandate_sig, checkout_mandate_links, payment_mandate_sig, payment_links, payment_amount, payment_payee, within_max_amount, within_categories, within_currency, within_deadline, within_window, receipts, audit_order`; `GET /api/orders/{order_id}/verify`.
- Frontend: `VerifyResult` Zod, `api.verifyEvidence(orderId)`, `useVerifyEvidence()` mutation, `EvidenceVerify` component, `i18n review.verify.*`.

---

### Task 1: Backend tests first

**Files:** Create `backend/tests/test_verify_bundle_links.py`

- [ ] **Step 1: Failing tests** (harness `h`; `h.held()` makes a HELD order with all closed mandates)

```python
from daraji_backend.ap2 import mandates
from daraji_backend.ap2.bundle import verify_bundle


def check(res, cid):
    return next(c for c in res["checks"] if c["id"] == cid)


async def test_clean_bundle_passes_every_link(h):
    order = await h.held()
    res = verify_bundle(h.service.evidence_bundle(order.order_id), detailed=True)
    assert res["ok"] and res["problems"] == []
    assert all(c["ok"] for c in res["checks"])
    assert {"payment_amount", "within_max_amount", "within_categories", "within_deadline"} <= {c["id"] for c in res["checks"]}


async def test_default_shape_is_unchanged(h):
    order = await h.held()
    assert verify_bundle(h.service.evidence_bundle(order.order_id)) == {"ok": True, "problems": []}


async def test_tampered_payment_amount_fails_with_numbers(h):
    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    b["payment_mandate"] = mandates.sign_payment_mandate(b["checkout_jwt"], 1.0, "GEL", order.merchant_id)
    res = verify_bundle(b, detailed=True)
    assert not res["ok"] and "payment_mandate: amount differs from signed checkout" in res["problems"]
    c = check(res, "payment_amount")
    assert not c["ok"] and "1.00" in c["detail"] and "129.00" in c["detail"]


async def test_checkout_outside_open_mandate_categories_and_deadline(h):
    order = await h.held()
    b = h.service.evidence_bundle(order.order_id)
    b["open_mandate"] = mandates.sign_open_mandate(
        "MND-X",
        {"max_amount": 500, "currency": "GEL", "categories": ["accessories"], "deadline": "2020-01-01"},
        600,
    )
    res = verify_bundle(b, detailed=True)
    assert not check(res, "within_categories")["ok"] and not check(res, "within_deadline")["ok"]
    assert "headphones" not in str(check(res, "within_categories"))  # the checkout's category value is not echoed
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_verify_bundle_links.py -q` -> FAIL (`unexpected keyword argument 'detailed'`).

### Task 2: verify_bundle with checks, endpoint

**Files:** Modify `backend/src/daraji_backend/ap2/bundle.py`, `backend/src/daraji_backend/orchestrator/app.py`; Modify `docs/research/ai-agent/ap2-conformance.md` (evidence row)

- [ ] **Step 1:** Refactor `verify_bundle`: add `checks: list[dict] = []`, `def rec(cid, ok, detail="")` that appends `{"id": cid, "ok": ok, "detail": detail}` and `problems.append(detail)` when `not ok and detail`; keep every legacy problem string identical (the T1 test and `tests/test_ap2_jti.py` match on them). Add the five `within_*` checks after the existing max-amount check, reading `om.get("categories")`, `om.get("currency")`, `om.get("deadline")`, `om.get("exp")` (skip with a warning when the claim is absent). Detail strings carry numbers only, for example `f"{pm_amount:.2f} vs {co_total:.2f}"` as the `payment_amount` detail while the `problems` entry keeps the legacy sentence.
- [ ] **Step 2:** Return `{"ok", "problems", ["warnings"], ["checks" if detailed]}` keeping the existing key rule for `warnings`.
- [ ] **Step 3:** In `orchestrator/app.py` next to `bundle`: `@app.get("/api/orders/{order_id}/verify")` returning `verify_bundle(service.evidence_bundle(order_id), detailed=True)`.
- [ ] **Step 4:** `uv run pytest tests/test_verify_bundle_links.py tests/test_ap2_jti.py tests/scenarios -q`, then `uv run pytest -q` and `uv run ruff check .`. **Step 5:** update the "Evidence bundle verification" row in `ap2-conformance.md` (closed mandates checked inside the open mandate), commit `git -c commit.gpgsign=false commit -m "AI-44: verify_bundle checks mandates inside the open mandate, detailed result and /verify endpoint"`.

### Task 3: Frontend button and check list

**Files:** Modify `frontend/src/api/schemas.ts`, `endpoints.ts`, `hooks.ts`, `fixtures.ts`, `schemas.test.ts`, `frontend/src/pages/review-page.tsx`, `frontend/src/i18n/ka.ts`, `en.ts`; Create `frontend/src/features/review/evidence-verify.tsx`, `frontend/src/features/review/evidence-checks.ts`, `evidence-checks.test.ts`

- [ ] **Step 1: Failing test** (pure ordering and grouping helper, plus schema)

```ts
import { describe, expect, it } from "vitest";
import { VerifyResult } from "@/api/schemas";
import { groupChecks } from "./evidence-checks";

const sample = {
  ok: false,
  problems: ["payment_mandate: amount differs from signed checkout"],
  warnings: [],
  checks: [
    { id: "payment_amount", ok: false, detail: "1.00 vs 129.00" },
    { id: "open_mandate_sig", ok: true, detail: "" },
  ],
};

describe("evidence checks", () => {
  it("parses the verify payload", () => expect(VerifyResult.parse(sample).checks).toHaveLength(2));
  it("lists failures first and keeps the known order otherwise", () => {
    const ids = groupChecks(VerifyResult.parse(sample).checks).map((c) => c.id);
    expect(ids).toEqual(["payment_amount", "open_mandate_sig"]);
  });
});
```

- [ ] **Step 2:** `cd frontend && npx vitest run src/features/review/evidence-checks.test.ts` -> FAIL. **Step 3:** `VerifyResult = z.object({ ok: z.boolean(), problems: z.array(z.string()), warnings: z.array(z.string()).default([]), checks: z.array(z.object({ id: z.string(), ok: z.boolean(), detail: z.string() })) })`; `api.verifyEvidence = (orderId) => request(\`/orders/${id(orderId)}/verify\`, VerifyResult)` (copy the shape of `bundle` in `endpoints.ts`); `useVerifyEvidence` as a `useMutation` (click-triggered GET). `EvidenceVerify`: shadcn `Button` "Verify evidence", `Skeleton` while pending, list with `CheckCircle2` or `XCircle` (lucide), label from `t.review.verify.check[id]` (fallback to the raw id for unknown ids), `detail` shown in `font-mono text-xs` as plain text, overall `Badge`. Mount it in `Detail` below the signatures badge. Keys under `review.verify` for title, button, passed, failed and one label per check id (15), in both dictionaries (`dict.test.ts` enforces equal keys).
- [ ] **Step 4:** `npx vitest run && npm run build && npm run lint`. **Step 5:** manual: `supabase start`, backend and frontend dev servers, drive a purchase to HELD (demo buttons), open `/review`, click the button: all green; then tamper test through the API is covered by the backend test. Commit `AI-44: Verify evidence button with per-link results`.

## Acceptance criteria

- [ ] Tampered payment amount fails with a clear reason and numbers (`payment_amount` red, "1.00 vs 129.00"), both in the API and in the UI.
- [ ] A checkout outside the open mandate's categories or delivery window fails its own check.
- [ ] `/api/orders/{id}/bundle` response shape unchanged; T1 to T12 green; frontend build and lint pass.

## Risks

- Open mandate claims are `MandateTerms.model_dump(mode="json")`: `deadline` is an ISO date string, `categories` a list; if `contracts.py` changes shape (AI-42 option B adds `intent`) these reads must follow.
- `exp` of the open mandate is at least one hour or the end of the delivery day (`confirm_mandate`), so `within_window` compares against that, not against "now".
- A genuine expired checkout JWT still verifies here (`verify_exp=False`) on purpose; the judge sees the signature facts, P4 handled expiry at purchase time. Say so in the tooltip text.
- Owner: Lazare; `ap2/bundle.py` and `orchestrator/app.py` are backend (Nika) so review there; the endpoint is a new API shape both owners agree on.
