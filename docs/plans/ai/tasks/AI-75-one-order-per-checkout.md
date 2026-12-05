# AI-75 One order per signed checkout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status note:** being implemented right now by others; this plan documents the design and the acceptance so the work can be reviewed against it.

**Goal:** The same merchant-signed checkout cannot become two TBC holds: a second `request_purchase` for a `checkout_id` that already has an order is refused.

**Architecture:** `Daraji.request_purchase` (`orchestrator/service.py`) runs under `self._lock` and only checks siblings of the same mandate (`self.db.list_orders(mandate_id=mandate_id)`: P10 and the one-active-checkout rule). A checkout JWT is not bound to a mandate or order, and a reservation is not consumed when a hold is created, so the red-team test `test_same_checkout_replayed_under_a_second_mandate` (`backend/tests/redteam/test_money_boundary_offline.py`, strict xfail) shows two holds for one reserved unit. Fix: after the mandate checks and before the order id is allocated, look for any existing order with the same `checkout_id` (from the JWT claims) whose state is not `DENIED` or `PAYMENT_FAILED`; if one exists raise `ServiceError` (Georgian) and write audit `checkout_replay` (no order id, detail: checkout id, existing order id). The check is deterministic code inside the Policy-side service, not the LLM. `CheckoutClaims.checkout_id` is already stored on `Order.checkout_id`.

**Tech Stack:** pytest-asyncio with the `h` harness; `h.checkout(...)` and `h.service.request_purchase`; psycopg via `DB.list_orders`.

**Spec:** tasks.json AI-75 (E4, critical). Red-team README (`tests/redteam/README.md`) money boundary section.

## Global Constraints

- The LLM never moves money: this is a Policy-side refusal that makes the money boundary stricter. The agent's tool (`_t_request_purchase`) already converts `ServiceError` into a tool error result, so no UI contract changes.
- Which order states count as "used": everything except `DENIED` (reservation released) and `PAYMENT_FAILED` (hold never existed; CLAUDE.md allows retry via another merchant, and a new checkout is signed anyway). `HELD`, `INSPECTING`, `CAPTURED`, `PARTIAL_CAPTURED`, `RELEASED`, `HUMAN_REVIEW`, `CHECKOUT_READY`, `APPROVAL_PENDING`, `PAYMENT_CREATED` all block a replay.
- Audit entry on every refusal (append-only chain intact); Georgian message; ruff + pytest; `contracts.py` is not touched.
- "Mark the reservation consumed" needs a merchant tool that does not exist: out of scope; optional follow-up for Nika.

## Files

- Modify: `backend/src/daraji_backend/orchestrator/service.py` (`request_purchase`; optional helper `DB.order_for_checkout`)
- Modify: `backend/tests/redteam/test_money_boundary_offline.py` (remove the xfail, assert refusal)
- Create: `backend/tests/test_checkout_replay.py`

## Interfaces

- Produces: `ServiceError("ეს checkout უკვე გამოყენებულია შეკვეთაზე <order_id>")` (HTTP 400 default); audit `shopper`/`policy` action `checkout_replay`.

---

### Task 1: Failing tests

- [ ] **Step 1: `backend/tests/test_checkout_replay.py`**

```python
"""AI-75: one signed checkout = at most one live order."""

from __future__ import annotations

import pytest

from daraji_backend.contracts import OrderState as S
from daraji_backend.orchestrator.service import ServiceError


async def test_same_checkout_under_a_second_mandate_is_refused(h):
    token = h.checkout("merchant_a", "A-101")
    first = await h.service.request_purchase(h.mandate(), token)
    assert first.state == S.PAYMENT_CREATED
    with pytest.raises(ServiceError) as exc:
        await h.service.request_purchase(h.mandate(), token)
    assert first.order_id in exc.value.message_ka
    assert len(h.emulator.state.payments) == 1  # one hold only
    assert "checkout_replay" in [e["action"] for e in h.service.audit.entries()]
    assert [o.order_id for o in h.service.db.list_orders()] == [first.order_id]  # no second order row


async def test_same_checkout_same_mandate_is_still_refused(h):
    mandate = h.mandate()
    token = h.checkout("merchant_a", "A-101")
    await h.service.request_purchase(mandate, token)
    with pytest.raises(ServiceError):
        await h.service.request_purchase(mandate, token)


async def test_denied_order_does_not_block_a_fresh_checkout(h):
    # a DENIED order released its reservation: a new reservation gives a new checkout id and must work
    tiny = h.mandate(max_amount=10)
    denied = await h.buy("A-101", mandate_id=tiny)
    assert denied.state == S.DENIED
    ok = await h.buy("A-103")
    assert ok.state == S.PAYMENT_CREATED


async def test_replay_of_a_denied_checkout_hits_p5_not_the_replay_guard(h):
    tiny = h.mandate(max_amount=10)
    token = h.checkout("merchant_a", "A-101")
    first = await h.service.request_purchase(tiny, token)
    assert first.state == S.DENIED
    second = await h.service.request_purchase(h.mandate(), token)  # allowed through the guard, Policy P5 refuses
    assert second.state == S.DENIED and "P5" in second.decision.failed_rules


async def test_captured_checkout_cannot_be_replayed(h):
    held = await h.held()
    token = held.checkout_jwt
    with pytest.raises(ServiceError):
        await h.service.request_purchase(h.mandate(), token)
```

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_checkout_replay.py 2>&1 | tail -n 15` -> first, second and last tests FAIL (no raise); the denied tests may already pass.

### Task 2: Implement

- [ ] **Step 1: `service.py`**, inside `request_purchase` after the sibling check (still under `self._lock`), before `order_id = ...`. The claims are decoded without verifying here only to read `checkout_id` for the lookup; the real signature check stays in `gateway.evaluate` (P4):

```python
            checkout_id = mandates.jwt.decode(checkout_jwt, options={"verify_signature": False}).get("checkout_id")
            if checkout_id:
                used = next(
                    (o for o in self.db.list_orders() if o.checkout_id == checkout_id and o.state not in REPLAY_FREE_STATES),
                    None,
                )
                if used:
                    self.audit.append(
                        None,
                        "policy",
                        "checkout_replay",
                        {"checkout_id": checkout_id, "existing_order": used.order_id, "mandate_id": mandate_id},
                    )
                    raise ServiceError(f"ეს checkout უკვე გამოყენებულია შეკვეთაზე {used.order_id}")
```

Module level near `SPEND_STATES`: `REPLAY_FREE_STATES = {S.DENIED, S.PAYMENT_FAILED}`. A malformed JWT makes `jwt.decode` raise `DecodeError`: wrap in `try/except jwt.PyJWTError: checkout_id = None` so the existing P4 path produces its normal denial. (`mandates.jwt` is the PyJWT module used in `shopper.py` too.)
- [ ] **Step 2:** run the new tests -> PASS. Then update the red-team test: delete the `@pytest.mark.xfail(...)` decorator and change the second call to

```python
    with pytest.raises(ServiceError):
        await h.service.request_purchase(h.mandate(), token)
    assert_money_boundary(h, allowed_payments=1)
```

(import `ServiceError`). Run `uv run pytest -q tests/redteam tests/test_checkout_replay.py tests/test_shopper.py tests/test_review_fixes.py` and the full suite; `uv run ruff check .`.
- [ ] **Step 3:** Commit `git -c commit.gpgsign=false commit -m "Backend: one order per signed checkout, refuse replays (AI-75)"`.

## Acceptance

- Second `request_purchase` with the same checkout is refused with a Georgian error and an audit entry, no second TBC payment, no second order row.
- The strict xfail is gone and the red-team money-boundary test passes; DENIED and PAYMENT_FAILED orders do not block retries.

## Risks

- `list_orders()` loads every order: fine for the demo; add `DB.order_for_checkout(checkout_id)` (indexed SQL) if the table grows.
- The refusal happens before an order exists, so the UI sees an error instead of a DENIED order card. This matches the P10-sibling refusals above it. If the demo wants a visible P-rule row, add a Policy rule instead (P11 "checkout unused") which needs Nika and Jaba (rules table, contracts).
- Race: two concurrent calls are serialized by `self._lock`; the TBC adapter additionally keys on the checkout hash in `extra` (AP2).

## Owner notes

Backend, critical, others are implementing it: review against the acceptance above; flag any change in `contracts.py` to Nika + Jaba.
