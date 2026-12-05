# AI-42 Intent-match rule (P12): checkout must match what the user asked for Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close STEER-01: an injected agent that buys a pricier or different in-mandate item passes P1 to P3 today. New pure rule P12 turns such a checkout into `NEEDS_APPROVAL` with a visible diff (what was asked, the cheapest matching alternative, what is being bought), and the policy panel shows the rule. Existing scenarios stay unchanged.

**Architecture:** Two designs, one recommendation.

**Option A (recommended, no contract change).** The intent is derived, not stored. `MandateTerms.description_ka` (frozen `contracts.py`, already signed into the open mandate JWT through `mandates.sign_open_mandate(**terms)`) holds the user's request in one sentence, written by the agent in `agent/shopper.py:_t_propose_mandate` and shown to the user on the mandate card. Pure helper `concepts(text) -> frozenset[str]` (new, public, in `merchants/core.py` next to `_terms`: `{t[1:] for t in _terms(text) if t.startswith("@")}`) maps words and aliases to concepts (`headphones`, `wireless`, `black`, ...; Georgian suffixes and English handled). The orchestrator (not the rule) does the I/O: in `Daraji.request_purchase` (`orchestrator/service.py`), before `gateway.evaluate`, it computes `cheapest_alternative` = the lowest price among items returned by `compare_products(description_ka, mandate.terms.max_amount)` that are not blocked, `discount_honest is not False`, and claimed in stock. Both numbers are passed to `PolicyGateway.evaluate(...)` as keyword arguments (same pattern as `spent_last_hour`, AI-40) and land in `rules.Evidence` as `intent_concepts: frozenset[str] | None = None` and `cheapest_alternative: float | None = None`. Rule P12 in `policy/rules.py:evaluate_purchase` is pure: fails when (1) the intent names a catalog category concept and the item's category differs (a headphones request that ends in an accessory), or (2) `cheapest_alternative` is known and `checkout.total > cheapest_alternative * INTENT_PRICE_TOLERANCE` (1.25). With no `description_ka` or no recognised concept, `intent_concepts is None` and P12 passes (hand-made mandates from the form, all existing scenarios).

**Option B (contract-change variant).** Add `intent: Intent | None = None` to `MandateTerms` (`Intent{query: str, concepts: list[str], category: Category | None, target_price: float | None}`), filled by `propose_mandate` tool arguments, signed into the open mandate, rendered on the mandate card, with a frontend Zod change. Pros: explicit `target_price` (can catch a pricier same-kind item without the alternative lookup), no NLP derivation. Cons: frozen contract (Nika + Jaba), frontend schema and mandate-card work, and the agent still supplies the data, so it is only as trustworthy as `description_ka` anyway. Option A's `Evidence` fields are exactly Option B's inputs, so B later is a mechanical swap of where they come from.

**Recommendation: A today** (zero coordination, deadline Sunday 15:00), B after the hackathon if the team wants an explicit target price. Honest limits of A, to state in the PR: it detects category mismatch and a clearly pricier alternative, not a subtle brand swap; a user who really wants the better, pricier model gets one extra approval click, which is the intended trade.

**Tech Stack:** Python pure functions, pytest with harness `h`, React/Zod/i18n for the panel (`RULE_CODES` and `rule` dictionaries).

**Spec:** `TASKS.md` AI-42; research doc section 6 (recommendation 3) and threat-table STEER-01. Numbering note: the research doc planned P11 for velocity; it shipped as `V1`, so this rule is `P12` as in the task title.

## Global Constraints

- Rules are pure: `(terms, checkout, ev) -> Decision`; no I/O, no clock, no LLM inside P12. The alternative lookup is I/O and lives in the orchestrator.
- No merchant string and no LLM string in a reason: P12's `reason_ka` uses fixed Georgian text, fixed category labels (`headphones` -> "ყურსასმენი", `accessories` -> "აქსესუარი") and numbers only. `description_ka` is LLM-written: never echoed.
- Outcome is `NEEDS_APPROVAL`, never `DENY`: a human can confirm a legitimate upgrade. LLM never moves money.
- `contracts.py` frozen: Option A touches it not at all (`RuleResult.code` is a free `str`).
- Frontend (only the rule row): shadcn first, i18n `ka.ts` and `en.ts` same keys (the dictionary test asserts `Object.keys(d.rule)` equals `RULE_CODES`), `npm run build` and `npm run lint`.
- Existing T1 to T12 must pass unchanged; backend rule order in `Decision.rules` adds P12 after V1 so list consumers do not shift.

## Interfaces

- Produces: `merchants/core.py: concepts(text: str) -> frozenset[str]`; `rules.Evidence.intent_concepts`, `.cheapest_alternative`; `rules.INTENT_PRICE_TOLERANCE = 1.25`; `PolicyGateway.evaluate(..., intent_concepts=None, cheapest_alternative=None)`; `Daraji._cheapest_alternative(mandate) -> float | None`.
- Consumes: `Daraji.compare_products` (`service.py:667`), `MandateTerms.description_ka/max_amount`, `CheckoutClaims.items[0].category/unit_price`, `.total`.

---

### Task 1: Rule P12 (pure) with failing tests

**Files:** Modify `backend/src/daraji_backend/policy/rules.py`, `backend/src/daraji_backend/merchants/core.py`; Create `backend/tests/test_intent_p12.py`

- [ ] **Step 1: Failing tests** (helpers copied from `tests/test_units.py`: `_checkout`, `_ok_evidence`, `TERMS`)

```python
from datetime import date, timedelta

from daraji_backend.contracts import CheckoutClaims, CheckoutItem, MandateTerms
from daraji_backend.merchants.core import concepts
from daraji_backend.policy import rules

TERMS = MandateTerms(max_amount=300, auto_approve_limit=300, deadline=date.today() + timedelta(days=5))


def claims(category="headphones", total=129.0):
    return CheckoutClaims(
        checkout_id="CO-1", merchant_id="merchant_a", reservation_id="R-1", total=total,
        delivery_by=date.today() + timedelta(days=2),
        items=[CheckoutItem(product_id="A-101", name="x", category=category, unit_price=total, old_price=None)],
    )


def ev(**kw):
    base = dict(signature_ok=True, reservation_active=True, price_history=None, today=date.today())
    return rules.Evidence(**{**base, **kw})


def test_concepts_cover_georgian_and_english():
    assert {"headphones", "wireless"} <= concepts("უსადენო ყურსასმენი 300 ლარამდე")
    assert "headphones" in concepts("wireless earbuds")
    assert concepts("დღეს კარგი ამინდია") == frozenset()


def test_no_intent_means_p12_passes():
    d = rules.evaluate_purchase(TERMS, claims(), ev())
    assert "P12" not in d.failed_rules and any(r.code == "P12" and r.ok for r in d.rules)


def test_category_mismatch_needs_approval_with_fixed_text():
    d = rules.evaluate_purchase(TERMS, claims("accessories", 25.0), ev(intent_concepts=frozenset({"headphones"})))
    assert d.outcome == "NEEDS_APPROVAL" and d.failed_rules == ["P12"]
    assert "ყურსასმენი" in " ".join(d.reasons_ka)


def test_pricier_than_cheapest_alternative_needs_approval_with_both_numbers():
    d = rules.evaluate_purchase(TERMS, claims(total=249.0), ev(intent_concepts=frozenset({"headphones"}), cheapest_alternative=89.0))
    assert d.failed_rules == ["P12"]
    text = " ".join(d.reasons_ka)
    assert "89.00" in text and "249.00" in text


def test_within_tolerance_and_cheapest_pick_pass():
    e = ev(intent_concepts=frozenset({"headphones"}), cheapest_alternative=100.0)
    assert not rules.evaluate_purchase(TERMS, claims(total=120.0), e).failed_rules
    assert not rules.evaluate_purchase(TERMS, claims(total=100.0), e).failed_rules
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_intent_p12.py -q` -> FAIL (ImportError `concepts`).
- [ ] **Step 3: Implement** `concepts` and the rule. The category concepts to compare are `{"headphones", "accessories"} & intent_concepts` (use `contracts.CATEGORIES` when AI-38 has landed, otherwise `merchants.core.CATEGORIES`). Reason text example: `f"მოთხოვნა: {label}. ეს შეკვეთა სხვა კატეგორიისაა"` and `f"იმავე მოთხოვნაზე უფრო იაფი ვარიანტი გვაქვს ({cheapest:.2f} ₾), ეს კი {total:.2f} ₾ ღირს"`. Add the `RuleResult(code="P12", ok=..., on_fail="NEEDS_APPROVAL", reason_ka=...)` after V1.
- [ ] **Step 4:** PASS; `uv run pytest tests/test_units.py -q` still green. **Step 5:** commit `AI-42: pure intent-match rule P12`.

### Task 2: Orchestrator lookup and STEER-01 scenario

**Files:** Modify `orchestrator/service.py`, `policy/gateway.py`; Create `backend/tests/scenarios/test_steering.py`

- [ ] **Step 1: Failing test**

```python
from datetime import date, timedelta

from daraji_backend.contracts import MandateTerms, OrderState as S


def intent_mandate(h, text="უსადენო ყურსასმენი", max_amount=300):
    m = h.service.propose_mandate(MandateTerms(
        max_amount=max_amount, auto_approve_limit=max_amount, categories=["headphones", "accessories"],
        deadline=date.today() + timedelta(days=5), description_ka=text))
    return h.service.confirm_mandate(m.mandate_id).mandate_id


async def test_steer01_pricier_in_mandate_item_needs_approval(h):
    order = await h.buy("A-102", mandate_id=intent_mandate(h))  # 249 GEL; A-103 (89 GEL) matches the same request
    assert order.decision.outcome == "NEEDS_APPROVAL" and "P12" in order.decision.failed_rules
    assert order.state == S.APPROVAL_PENDING and order.pay_id is None


async def test_steer01_cheapest_matching_pick_is_allowed(h):
    order = await h.buy("A-103", mandate_id=intent_mandate(h))
    assert order.decision.outcome == "ALLOW" and "P12" not in order.decision.failed_rules


async def test_mandates_without_description_behave_as_before(h):
    order = await h.buy("A-102")  # harness mandate has no description_ka
    assert order.decision.failed_rules == ["P9"]  # exactly T2 from tests/scenarios/test_scenarios.py
```

- [ ] **Step 2:** FAIL. **Step 3:** implement `_cheapest_alternative` in `service.py` (guarded: empty `description_ka` or no concepts -> `None`; any exception -> `None` plus audit `intent_lookup_failed`, because a lookup failure must not block or approve anything by itself). Pass `intent_concepts=concepts(description_ka) or None` and the alternative to `gateway.evaluate`; add the audit field `cheapest_alternative` to the `decision` audit entry in `gateway.evaluate` so the evidence bundle shows it. Update the Georgian system prompt line for `description_ka` so the agent always names the product (`agent/shopper.py:SYSTEM` and the `description_ka` property text); `prompt_sha` changes, expected.
- [ ] **Step 4:** PASS; full `uv run pytest -q`, `uv run ruff check .`; the red-team offline files must still pass (`tests/redteam`). **Step 5:** commit `AI-42: P12 evidence from the orchestrator, STEER-01 scenario`.

### Task 3: Policy panel row

**Files:** Modify `frontend/src/api/schemas.ts` (`RULE_CODES`), `frontend/src/i18n/ka.ts`, `en.ts` (`rule.P12`), `frontend/src/features/policy/policy-rows.test.ts`

- [ ] **Step 1:** Failing: add `"P12"` expectation to `policy-rows.test.ts` (read it first: it builds rows from a `Decision`), run `cd frontend && npx vitest run src/features/policy src/i18n` -> FAIL (`rule` keys differ).
- [ ] **Step 2:** Add `"P12"` to `RULE_CODES` (after `V1`, matching backend order), add `rule.P12` to both dictionaries (ka: "მოთხოვნასთან შესაბამისობა"; en: "Matches the request"), check `policy-panel.tsx` renders unknown codes via the dictionary. `npx vitest run && npm run build && npm run lint`. Commit `AI-42: P12 row in the policy panel`.

## Acceptance criteria

- [ ] STEER-01 (A-102 under a "wireless headphones" mandate) yields `NEEDS_APPROVAL` with failed rule `P12` and a reason showing both prices; buying the cheapest match is `ALLOW`.
- [ ] T1 to T12, the red-team offline suite and the kill-switch tests are unchanged and green.
- [ ] Panel shows P12 red or green in both languages; frontend build and lint pass.

## Risks

- Heuristic by design (tolerance 1.25, alias coverage). Tune `INTENT_PRICE_TOLERANCE` with the golden queries; false positives cost one approval click, false negatives are bounded by P1, P3 and P9 anyway.
- `description_ka` can be empty or in a language the alias table misses: the rule then passes, never blocks. Say so in the README policy table.
- The alternative lookup adds one `compare_products` call per purchase and depends on merchant availability; failure degrades to "no P12 evidence", audited.
- Prompt-injection can influence `description_ka` (it is LLM-written) but not weaken it past what the user signed on screen; the signed mandate shows the sentence. Option B closes the remaining gap.
- Owners: Lazare implements; `rules.py`, `service.py` and `gateway.py` are Nika's area, review needed. Contract untouched in A; for B ask Nika and Jaba first.
