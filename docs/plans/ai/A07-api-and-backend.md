# A07 API and backend for the AI (epic E7, tasks AI-63..AI-78)

Owner: Lazare (backend files are Nika's folder: coordinate before merging to `main`; `contracts.py` and `policy/settlement.py` changes need Nika + Jaba). Branch: `lazare`. Written 2026-12-05 from the code on `lazare` after commit `cbfcfea`. One plan per task: `tasks/AI-NN-<slug>.md`.

## Goal

Give the AI features a small, validated, observable HTTP surface: bounded chat input, a typed error contract, LLM status and cost visibility, inspection detail, chat history, abuse limits, an admin token for the dangerous buttons, and Zod sync so the UI never trusts an unvalidated field. AI-75..AI-78 close the red-team findings that live in the same backend.

## Architecture

- One FastAPI app, `create_app(service, shopper)` in `backend/src/daraji_backend/orchestrator/app.py`; routes are closures over `service` and `shopper`. Existing style kept: REST with path params (`/api/chat/{session_id}/steps`, `/api/orders/{order_id}/cost`), `ServiceError -> {"error": "<ka>"}`, `HTTPException -> {"detail": ...}`, 422 -> `{"detail": [{msg}]}`. The frontend `errorMessage()` in `frontend/src/api/client.ts` already reads all three.
- `shopper` is `None` when `LLM_PROVIDER=mock`: every chat route answers 503 and `llm_status` reports "off". All new chat routes follow that rule.
- LLM state lives on `shopper.llm` (a `FallbackLLM` with `breaker_open`, `last_provider`, `fallbacks`, `primary`, `backup` when Gemini + Groq are configured, else a single provider). A helper `llm_status(llm)` in `agent/llm.py` is the only reader (AI-69).
- Usage numbers come from `llm_calls` through `DB` methods in `orchestrator/db.py` (AI-49 sink: `usage.set_usage_sink(db.insert_llm_call)`); in-process counters in `agent/usage.py` (`session_cost`) are only a fast path.
- Inspection detail is the last `verdict` audit entry (`service.py` writes `verdict.model_dump() | inspector.last_meta`: `samples`, `agreement`, `degraded`, `provider`, `model`, `prompt_sha`).
- Frontend: every new response gets a Zod schema in `frontend/src/api/schemas.ts`, a function in `endpoints.ts`, a hook in `hooks.ts` (AI-73).
- Tests: backend `h` harness (`backend/tests/conftest.py`: `h.api` httpx client over the orchestrator ASGI app, `h.service`, shopper is `None`; for chat routes build `create_app(h.service, <stub or Shopper>, run_background=False)` as the kill-switch and shopper tests do). Frontend vitest.

## Global constraints

- Invariants (CLAUDE.md): the LLM never moves money; only Policy calls the payment adapter; merchant free text stays quarantined; Policy P1-P10 hold when the agent is manipulated. No endpoint here adds a payment path.
- No secrets in responses, logs or the bundle. `ADMIN_TOKEN` is read through pydantic-settings only; the browser keeps it in `sessionStorage`, never in `VITE_*`.
- User-visible backend text is Georgian Mkhedruli; code, docs, commits English. Frontend strings in `i18n/ka.ts` + `en.ts` with the same keys; backend Georgian rendered with `<Ka>`.
- Backend: `cd backend && uv run ruff check . && uv run pytest -q` (local `supabase start`). Frontend: `npm run build`, `npm run lint`, `npm test`.
- New settings go into `backend/.env.example` in the same commit. Commits unsigned: `git -c commit.gpgsign=false commit`.

## Task list

| ID | Tier | Area | Status | Summary |
| --- | --- | --- | --- | --- |
| [AI-63](tasks/AI-63-chat-input-validation.md) | critical | backend | todo | `ChatIn`: message 1..2000 stripped, session id `^[A-Za-z0-9_-]{1,64}$`; 422 before any LLM call |
| [AI-64](tasks/AI-64-chat-error-contract.md) | P0 | fullstack | todo | chat reply carries `error_kind` + `retryable`; retry button only when retryable |
| [AI-65](tasks/AI-65-admin-token.md) | P1 | fullstack | todo | `ADMIN_TOKEN` guards `/api/admin/*` and `/api/demo/*` via `X-Admin-Token`; health reports `admin_open` |
| [AI-66](tasks/AI-66-chat-rate-limit.md) | P1 | backend | todo | sliding window 10/min per session, 30/min per IP; 429 + `Retry-After`, audited |
| [AI-67](tasks/AI-67-session-ttl-cleanup.md) | P1 | backend | todo | drop idle sessions (6 h) and their cost counters; never a busy one |
| [AI-68](tasks/AI-68-chat-history-and-reset.md) | P1 | fullstack | todo | `GET /api/chat/{id}` history, `POST /api/chat/{id}/reset`; hydrate UI. Needs AI-20 for restart survival |
| [AI-69](tasks/AI-69-llm-status-health.md) | P0 | fullstack | todo | `health.llm_status` + header chip (Gemini / Backup: Groq / LLM off) |
| [AI-70](tasks/AI-70-usage-api-cost-widget.md) | P1 | fullstack | todo | `GET /api/llm/usage`, `GET /api/chat/{id}/cost`, audit-page widget |
| [AI-71](tasks/AI-71-inspection-detail-api.md) | P0 | fullstack | todo | `GET /api/orders/{id}/inspection`; "3/3 agreed" and "backup model" badges |
| [AI-72](tasks/AI-72-product-promo-detail.md) | P2 | fullstack | todo | sanitized product and promo detail endpoints, typed fields only |
| [AI-73](tasks/AI-73-zod-sync-live-contract.md) | P0 | frontend | todo | schemas, fixtures and live contract test for every new field |
| [AI-74](tasks/AI-74-api-reference-tags.md) | P1 | docs | todo | route tags + summaries, API map table updated |
| [AI-75](tasks/AI-75-one-order-per-checkout.md) | critical | backend | in progress (others) | one order per signed checkout; replay refused |
| [AI-76](tasks/AI-76-close-filter-gaps.md) | P0 | backend | in progress (others) | close the 12 red-team GAP xfails in `policy/injection.py` |
| [AI-77](tasks/AI-77-remove-filter-false-positives.md) | P0 | backend | in progress (others) | remove the 4 false positives |
| [AI-78](tasks/AI-78-enable-injection-classifier.md) | P1 | backend | todo | measure layer 3 (classifier) on/off, record the demo default |

Suggested order: AI-63 -> AI-64 -> AI-69 -> AI-71 -> AI-73 (P0 chain, one frontend pass) -> AI-66, AI-67, AI-65 -> AI-68 (after AI-20) -> AI-70 -> AI-72 -> AI-74 last (so the table lists everything). AI-75..AI-78 are independent and owned by whoever holds `policy/` and `service.py` at the moment.

## New and changed endpoints

Auth column: `-` = open, `admin` = `X-Admin-Token` when `ADMIN_TOKEN` is set (AI-65), empty token keeps today's open behaviour.

| Method | Path | Request | Response | Auth | Task |
| --- | --- | --- | --- | --- | --- |
| POST | `/api/chat` (changed) | `{session_id?: ^[A-Za-z0-9_-]{1,64}$, message: 1..2000 chars, lang?: ka\|en}` | `ChatReply` + `error_kind?`, `retryable?`; 422 on bad input; 429 + `Retry-After` when limited; 503 in mock | - | AI-63, 64, 66 |
| GET | `/api/chat/{session_id}/steps` (changed) | `?since=` | `StepsPage`; session id pattern enforced | - | AI-63 |
| GET | `/api/chat/{session_id}` (new) | - | `{session_id, turns: [{turn, role, text, events[], error?}]}` | - | AI-68 |
| POST | `/api/chat/{session_id}/reset` (new) | - | `{reset: true}`; 409 while busy | - | AI-68 |
| GET | `/api/chat/{session_id}/cost` (new) | - | `{session_id, calls, tokens_in, tokens_out, cost_usd}` | - | AI-70 |
| GET | `/api/health` (changed) | - | existing fields + `llm_status {primary, backup, breaker_open, last_provider, fallbacks}` + `admin_open` | - | AI-69, 65 |
| GET | `/api/llm/usage` (new) | `?since=<ISO>` | `{since, rows: [{provider, model, purpose, calls, tokens_in, tokens_out, cost_usd, fallback_rate, error_rate, p95_ms}]}` | - | AI-70 |
| GET | `/api/orders/{order_id}/inspection` (new) | - | `{order_id, verdict, samples, agreement, degraded, provider, model, at} \| verdict: null` | - | AI-71 |
| GET | `/api/products/{merchant_id}/{product_id}` (new) | - | typed product fields + real discount; 403 for a blocked merchant | - | AI-72 |
| GET | `/api/products/{merchant_id}/promo/{promo_id}` (new) | - | typed promo fields, no free text | - | AI-72 |
| GET | `/api/products/research` (new, A08) | `?merchant_id=&product_id=` | `ProductResearch` | - | AI-81 |
| POST | `/api/admin/payments` (changed) | `{enabled, reason}` | `{payments_enabled}`; 401 on wrong token | admin | AI-65 |
| POST | `/api/demo/reset`, `/api/demo/orders/{id}/deliver`, `/api/demo/orders/{id}/fast-forward` (changed) | as today | as today; 401 on wrong token | admin | AI-65 |
| POST | `/api/purchase`, request_purchase via agent (changed) | as today | second use of one checkout -> 400 `{"error": "<ka>"}` | - | AI-75 |
| all | OpenAPI (changed) | - | tags `agent, mandates, orders, llm, admin, demo, audit, payments` + summaries | - | AI-74 |

## Frontend Zod follow-ups (all in AI-73 unless noted)

1. `ChatReply`: add `error_kind: z.enum(["unavailable","refused","truncated","invalid","auth"]).nullish()`, `retryable: z.boolean().nullish()` (AI-64).
2. `Health`: add `llm_status` object and `admin_open: z.boolean().optional()` (AI-69, AI-65); keep `llm_fallback`.
3. New `LlmStatus`, `OrderCost`, `SessionCost`, `LlmUsage`, `Inspection`, `ChatHistory`, `ProductDetail`, `PromoDetail`, `ProductResearch` (A08) schemas; `capped()` on every text field that reaches the DOM.
4. Fixtures in `frontend/src/api/fixtures.ts` for each, plus `contracts.test.ts` cases (fixture parses; unknown `error_kind` is rejected).
5. `live.test.ts`: `health.llm_status`, `orders/{id}/cost`, `orders/{id}/inspection` (null verdict before photos), `chat/{id}/cost` in mock mode returns 503 (asserted as `ApiError`).
6. `client.ts`: attach `X-Admin-Token` from `sessionStorage` to `/admin` and `/demo` requests only (AI-65).
7. `ApiError` gets `retryAfter?: number` for 429 (AI-66).

## Risks

- Rate limits and ids are in-memory: a restart resets them. Acceptable for the hackathon; note in README.
- `ADMIN_TOKEN` empty means open; `/api/health.admin_open` makes that visible so nobody ships it open by accident.
- Several tasks touch `app.py`: land them in the suggested order and rebase; each plan lists the exact route block it edits.
