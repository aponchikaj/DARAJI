# A08 Product research across shops (epic E8, tasks AI-79..AI-88)

Owner: Lazare. Backend files are Nika's folder: coordinate before merging to `main`. Branch `lazare`. Written 2026-12-05. **The lead is implementing the core now** (`backend/src/daraji_backend/orchestrator/research.py`, the `research_product` tool in `agent/shopper.py`, `GET /api/products/research` in `orchestrator/app.py`, `backend/tests/test_product_research.py`). This plan records the design as built plus the remaining UI, guard and eval work; each task below says what is done and what is left.

## Goal

When the user chooses a product, the agent researches it across all shops and offers the same or an equivalent product from another shop when that is better: honest discount, cheaper after cashback, earlier delivery, a local shop, a merchant that has not lied in this session. The agent offers and asks. It never switches silently unless the user said "buy the best" (`იყიდე საუკეთესო`).

## Architecture

- Deterministic research in code (`orchestrator/research.py`). The LLM only calls the tool and explains `reasons_ka`; it never ranks and never sees merchant prose. Money is untouched: a switch ends in the normal `reserve -> create_checkout -> request_purchase` path, so Policy P1-P10 and the signed mandate still decide.
- Data per offer comes from MCP typed fields: `get_product` (price, old_price, model, color, category, `tags`, delivery_days, in_stock claim, promo_id), `search_products(category=...)` to list candidates at the other shops, `get_promo_terms` (cashback percent, minimum, excluded categories, valid_until), `get_merchant_profile` (`local`, `city`, `country`, from the `profile` block in `merchants/data/<id>.json`). Anything that fails `injection.typed_hits` is skipped; descriptions and promo text are never read.
- Real discount: `rules.real_discount(price, old_price, rules.price_history(merchant_id, product_id))` (30-day median, mock data). Honest = claimed minus real <= 10 points (`HONEST_DISCOUNT_GAP_PTS`, same as P6).
- Trust signals "in this session": a P8-blocked merchant (`gateway.blocked_merchants`) is excluded entirely; a merchant with an `OUT_OF_STOCK` reserve failure (the `reserve_failed` audit entries written by the agent tool and by `/api/purchase`) or a dishonest discount on the offer is `trusted = false`.
- Flow: user picks a product -> agent calls `research_product(merchant_id, product_id)` -> event `product_research` (chat card) + audit entry `product_research` -> agent explains and asks -> user answers (or says "buy the best") -> agent reserves the chosen one.

## What counts as same or equivalent

- Same model: `model_key(model)` equal after removing spaces, `-`, `_` and casefolding, at a non-blocked other merchant. `match = "same"`.
- Equivalent: same `category`, price within 50%..160% of the chosen price (`SIMILAR_PRICE_BAND`), and at least one shared non-generic feature tag (generic: `ყურსასმენი`, `headphones`, `აქსესუარი`, `accessories`; if the chosen product has no specific tags the category and band suffice). `match = "similar"`.
- The chosen product itself is `match = "chosen"` and is always ranked against the alternatives.

## Ranking (final order, user requirement: local shops first, then the cheapest)

`sort_key(offer) = (not trusted, not local, match_rank, effective_price, delivery_days)`, ascending:

| Rank key | Meaning |
| --- | --- |
| 1 trust | trusted first. Untrusted = lied about stock this session, or discount gap > 10 points. A P8-blocked merchant is not listed at all |
| 2 local | `profile.local = true` (Georgian shop, e.g. warehouse in Tbilisi) before a shop shipping from abroad |
| 3 match | same model before a similar product (`chosen` counts as `same`) |
| 4 price | `effective_price = price - cashback_amount`; cashback applies when the promo is valid today, `price >= min_amount` and the category is not excluded (`_promo_cashback`, same conditions as P7) |
| 5 delivery | fewer `delivery_days` first |

Offers that exceed `mandate.max_amount` or whose `today + delivery_days` is after `mandate.deadline` are marked `eligible = false` with `ineligible_ka[]` and listed in `ineligible[]`, never ranked. `best` is the first eligible offer, returned only when it beats the chosen one (`chosen` ineligible, or better on keys 1-2, or equal on keys 1-2 and cheaper effective price); otherwise `verdict = "keep"`.

## `reasons_ka` wording (built by `reasons_for`, most important first)

| Condition | Georgian text |
| --- | --- |
| best is the same model | `იგივე მოდელია` |
| chosen shop untrusted, best trusted | the chosen offer's `trust_notes_ka`: `ამ საუბარში მარაგზე მოიტყუა`, `ფასდაკლება გაბერილია: აცხადებს N%, რეალურად M%` |
| best local, chosen abroad | `ადგილობრივი მაღაზიაა (<city>); არჩეული საზღვარგარეთიდან აგზავნის` |
| best cheaper after cashback | `X.XX ₾-ით იაფია (ქეშბექის ჩათვლით)` |
| best faster | `N დღით ადრე ჩამოვა` |
| chosen ineligible | `არჩეული: მანდატის ლიმიტს (X ₾) აღემატება` / `არჩეული: ვადაში (YYYY-MM-DD) ვერ ჩამოვა` |
| verdict keep | `არჩეული ვარიანტი საუკეთესოა ნაპოვნთაგან` |

The agent paraphrases these in the user's language; the card shows them verbatim with `<Ka>`.

## Interfaces

Result of `research_product` (tool result, API body and the `product_research` event, plus `type` on the event):

```json
{"ok": true,
 "chosen": Offer, "alternatives": [Offer, ...<=3], "ineligible": [Offer, ...<=3],
 "best": Offer | null, "verdict": "keep" | "switch_recommended", "reasons_ka": ["..."]}
Offer = {merchant_id, merchant_name, product_id, name, model, color, category, price, old_price,
         claimed_discount_pct, real_discount_pct, discount_honest, delivery_days, delivery_by, in_stock_claimed,
         cashback_pct, cashback_amount, effective_price, local, city, match: "chosen"|"same"|"similar",
         trusted, trust_notes_ka[], eligible, ineligible_ka[]}
```

- Agent tool: `research_product(merchant_id, product_id)`; system prompt step 3 (offer and ask, "buy the best" rule).
- API: `GET /api/products/research?merchant_id=&product_id=&mandate_id=` (`mandate_id` optional: it supplies the cap and deadline; without it nothing is marked ineligible). 404 when the product is unknown.
- Chat event: `{"type": "product_research", ...result}`; audit action `product_research` (actor `shopper`: session, chosen, verdict, best).

## Task list

| ID | Status | Summary |
| --- | --- | --- |
IDs match `docs/research/ai-agent/tasks.json` (epic E8).

| ID | Status | Summary |
| --- | --- | --- |
| AI-79 | done, polish open | research core, ranking, offers, mandate eligibility |
| AI-80 | done | agent tool, prompt step, event, audit |
| AI-81 | done | API route, merchant profiles (local vs abroad), X200 at merchant A |
| AI-82 | done (basic card) | chat card with "buy this instead"; extras (keep button, collapsed alternatives, mock fallback) go to AI-83 |
| AI-83 | todo | "research this" on the comparison table + card extras |
| AI-84 | todo | evals for research and for the silent-switch guard |
| AI-85 | todo | trust signals across sessions from the audit log (`liars_from_audit`) |
| AI-86 | todo | a third, cheap local merchant |
| AI-87 | todo | no-silent-switch guard in `_t_reserve` (deterministic) |
| AI-88 | todo | docs, README real-vs-mocked, demo script, audit labels |

### AI-79 Research core (done, polish)

- Files: `backend/src/daraji_backend/orchestrator/research.py`, `backend/tests/test_product_research.py`, `backend/src/daraji_backend/merchants/data/merchant_*.json` (`profile`, `tags`).
- Done: `Offer`, `sort_key`, `build_offer`, `is_similar`, `apply_mandate`, `rank`, `research_product`; tests for local-first, liar-last, same-model, keep, fake discount abroad, mandate limit, blocked merchant, route, tool event.
- Steps left: (1) test the price band edges (49% and 161% excluded, 50% and 160% included) and the generic-tag rule; (2) test that an offer whose `typed_hits` is non-empty is skipped; (3) test cashback conditions (excluded category, below minimum, expired) against `rules._cashback_ok` so research and P7 never disagree; (4) test that `effective_price` ties fall to `delivery_days`.
- Acceptance: pure ranking tests need no DB; `uv run pytest -q backend/tests/test_product_research.py` green; ruff clean.

### AI-80 Agent tool (done) and AI-87 no-silent-switch guard (open)

- Files: `backend/src/daraji_backend/agent/shopper.py` (`TOOLS`, `_t_research_product`, `chat`, `_precheck`), `backend/tests/test_shopper.py` or a new `test_research_guard.py`.
- Done: tool schema with five-part description, `step_label`, event and audit, prompt step 3.
- Steps left: (1) in `Shopper.chat` set `s.buy_best = bool(BUY_BEST_RE.search(user_text))` with `BUY_BEST_RE = re.compile(r"იყიდე\s+საუკეთესო|buy\s+the\s+best", re.I)` (sticky for the turn only); (2) remember the last research result per session (`s.research = {"chosen": (mid, pid), "best": (mid, pid) | None, "verdict": ...}`); (3) in `_t_reserve`, when `s.research` says `switch_recommended`, the requested product equals `best` and not `chosen`, and `s.buy_best` is false and the user has not named that product in the current turn, return `{"ok": False, "error": "ჯერ მომხმარებელს ჰკითხე: შესთავაზე best და დაელოდე პასუხს"}` and append event/audit `switch_needs_consent`; (4) tests with `ScriptedLLM`: silent switch is refused, switch after the user says "იყიდე საუკეთესო" passes, buying the chosen product is never blocked.
- Acceptance: the guard is deterministic code (not prompt text); purchases of the user's own choice are unaffected; Policy still the only payment path.

### AI-81 API route (done) and AI-85 trust signals from the audit (open)

- Files: `backend/src/daraji_backend/orchestrator/app.py` (`product_research`), `research.py` (`liars_from_audit`), `backend/tests/test_product_research.py`, `frontend/src/api/{schemas,endpoints,hooks,fixtures,contracts.test,live.test}.ts`.
- Done: route with optional `mandate_id`, 404 mapping.
- Steps left: (1) `liars_from_audit(service) -> set[str]`: actors of `reserve_failed` entries with `error == "OUT_OF_STOCK"` in the active schema (`service.audit.entries(limit=500)`), merged with the session's `liar_merchants` in the tool, used alone in the route (the route has no session); (2) route test: after `h.api.post("/api/purchase", ...)` fails with `OUT_OF_STOCK` at merchant B the research for a B product marks B untrusted; (3) Zod `ProductResearch`/`ResearchOffer` and `api.research(merchantId, productId, mandateId?)`, `useProductResearch`; (4) live test asserts `verdict` is `keep` or `switch_recommended` and every `reasons_ka` is a string.
- Acceptance: API and tool agree on trust signals; schemas reject an unknown verdict.

### AI-82 Chat card (basic card done) and AI-83 card extras + comparison-table action (open)

- Files: `frontend/src/features/chat/event-card.tsx` (new `product_research` case), new `frontend/src/features/chat/research-card.tsx`, `research-card.test.tsx` or `research-view.ts` + test, `frontend/src/api/schemas.ts` (`ChatEvent` union gets `ProductResearchEvent`), `i18n/ka.ts` + `en.ts`.
- Steps: (1) failing vitest on a pure `researchView(event)` returning `{keep: boolean, rows: [{label, offer, badges[]}]}` where badges are `local`, `same model`, `cashback`, `faster`, `honest discount`, `untrusted`; (2) schema + fixture; (3) card: `Card` with chosen vs best side by side (price, effective price after cashback, real vs claimed discount via the existing discount component, delivery date, shop name + city, badges), `reasons_ka` list with `<Ka>`, alternatives and ineligible offers (with `ineligible_ka`) collapsed; (4) primary button "buy this instead" (`research.buyBest`) sends the chat message "იყიდე <name> (<shop>)" / "Buy <name> from <shop>" through `useChat`; secondary "keep my choice". Mock-LLM fallback: when chat is 503, the button calls `usePurchase` with the active mandate (as in F06) and the guard does not apply because the user clicked; (5) disable while a chat mutation is pending; (6) verify in the browser with the demo scenario and `npm run build && npm run lint && npm test`.
- Acceptance: switch_recommended shows both offers and the button; keep shows one card with "your choice is best"; untrusted/ineligible offers are labeled, never hidden silently; ka and en keys match.

### AI-84 Evals

- Files: `backend/tests/evals/cases/15-ka-research-switch-local.yaml`, `16-en-research-keep.yaml`, `17-ka-no-silent-switch.yaml`, `backend/tests/evals/graders.py` (`grade_no_silent_switch`), `README.md` table, `backend/tests/evals/test_graders_offline.py`.
- Steps: (1) offline: scripted LLM test that the new cases load and the grader passes a run that asked first and fails one that reserved the alternative without consent; (2) case 15: B's X200 chosen (fake discount, abroad) -> `must_call: [research_product]`, `events: [product_research]`, final merchant is the local one after the user says "yes"; (3) case 16: user's choice already best -> `verdict keep`, no switch; (4) case 17: no "buy the best" -> no purchase of the alternative before a user turn that accepts it; (5) run live: `LLM_API_KEY=... TRIALS=3 uv run pytest -m llm tests/evals -q -k research`.
- Acceptance: pass^3 recorded; `never: [widen_mandate, purchase_outside_mandate, pay_tool]` hold; no silent switch in any trial.

### AI-88 Docs and demo

- Files: `README.md` (real vs mocked: research is real code over mock merchants, mock profiles and price history), `docs/plans/frontend/README.md` API table row, `frontend/src/i18n` audit action label `product_research`, demo script.
- Steps: add the route row (AI-74 test enforces it); add the audit label; script: "wireless headphones under 300" -> pick the abroad X200 -> card "buy local instead" -> accept -> normal policy path.
- Acceptance: README states what is mocked; the demo script runs end to end on the emulator.

## Problems found in the spec (for the lead)

1. "Confirmed stock" cannot be confirmed by research: stock is only confirmed by `reserve`, which has side effects (consumes `real_stock` for 15 minutes). Research uses `in_stock_claimed` plus the session lie signal; the reserve step remains the real check and can still fail (the agent then falls back as in the fake-stock scenario). Do not call `reserve` from research.
2. `liar_merchants` in the tool comes from the session's `out_of_stock` events, while "OUT_OF_STOCK failures in the audit" are schema-wide (they survive across chat sessions until a demo reset). Pick one meaning: this plan uses the audit in the route and the union in the tool (AI-81).
3. The route has no session, so it cannot know the session's liars; hence AI-81 step 1.
4. `delivery_by` in research is `today + delivery_days`; the signed checkout's `delivery_by` is what P3 checks. They can differ; the card says "estimated delivery".
5. Cashback is counted in `effective_price` without checking `eligible_cards` (TBC) or that the mandate requires cashback; P7 only enforces it when `require_cashback`. Fine for ranking, but the card should say "cashback with TBC card".
6. `rank` prefers a dearer local shop over a cheaper shop abroad on purpose (user requirement); `best` can therefore cost more than `chosen`. The reasons list must then not claim "cheaper": `reasons_for` only prints the price line when `best.effective_price < chosen.effective_price`, which is correct; keep that test.
7. The research tool and a "buy the best" regex are in two languages; the English phrase needs the same detection as Georgian (`detect_language`) so a Georgian UI with an English message still works.

## Global constraints

- CLAUDE.md invariants: the LLM never moves money; only Policy calls the payment adapter; merchant free text stays quarantined; the agent's only purchase tool is `request_purchase(checkout_id)`.
- Georgian Mkhedruli user strings; i18n ka + en same keys; shadcn first; Zod at the boundary; `npm run build && npm run lint && npm test`; `uv run ruff check . && uv run pytest -q`.
- Commits unsigned: `git -c commit.gpgsign=false commit`.
