# DARAJI frontend plan (React 19 + Vite 8)

Owner: Lazare. Branch: `lazare`. ClickUp: `DARAJI > Plans > Frontend (Lazare)` (tasks F01-F16); design tasks DS01-DS12 live in `Design (Lazare)`.
Written 2026-12-05 from the code on `lazare` at `9cc9553`. Deadline: Sun 6 Dec 15:00 (video + public repo). Checkpoint A 2:30 (request to HELD), Checkpoint B 3:30 (full cycle), code freeze 4:15.

One file per ClickUp task. Read this page first: it holds the API map and findings every task file relies on.

## 1. What exists today

| Piece | Where | State |
| --- | --- | --- |
| Toolchain | `frontend/package.json` | Vite 8.4, React 19.3, TypeScript 7 (`tsc -b`), Tailwind v4 (`@tailwindcss/vite`), oxlint, prettier (default config). |
| Libraries installed | same | TanStack Query 5, Zustand 5, React Hook Form 7 + `@hookform/resolvers`, Zod 4, react-router 7, sonner, lucide-react, GSAP 3 + `@gsap/react`, next-themes, radix-ui, `@supabase/supabase-js` (unused, must stay unused: browser never talks to Supabase). |
| shadcn | `src/components/ui/` | alert, badge, button, card, dialog, input, progress, scroll-area, separator, skeleton, sonner, table, tabs, textarea, tooltip. Style `radix-nova`, base color neutral. |
| Tokens | `src/index.css` | shadcn default tokens (oklch), Geist variable font. No brand tokens yet (DS03). |
| App | `src/App.tsx`, `App.css`, `assets/` | Vite starter page (hero + counter). Replaced in F01. |
| API layer | `src/api/*`, `src/store/ui.ts` | **Done (F03)**: Zod schemas, fetch wrapper, endpoint map, Query hooks, UI store, fixtures, 39 unit tests + live contract test. |
| Dev proxy | `vite.config.ts` | `/api` -> `http://localhost:8000`. |
| Tests | `vitest` 5.1 (added in F03), `npm test` | Node environment. `tsconfig.test.json` type-checks `*.test.ts` in `npm run build`. |

## 2. Backend API (what the UI calls)

All routes in `backend/src/daraji_backend/orchestrator/app.py`. Every one has a typed function in `src/api/endpoints.ts` and a hook in `src/api/hooks.ts`.

| Method + path | `api.*` | Hook | Returns | Used by |
| --- | --- | --- | --- | --- |
| GET `/api/health` | `health` | `useHealth` (10 s) | `Health` (payment_mode, llm, llm_status, payments_enabled, admin_open, audit_chain_ok) | F01 header, F15 backend-down banner, admin lock hint |
| POST `/api/chat` | `chat` | `useChat` | `ChatReply` (reply, events, mandate_id, steps); 429 + `Retry-After` past 10/min per session or 30/min per client | F05 |
| GET `/api/chat/{session}/steps?since=` | `chatSteps` | `useChatSteps` (1 s while busy) | `StepsPage` | F05 live steps |
| GET `/api/chat/{session}/events?since=` | `EventSource` | - | SSE `step` / `final` frames (Last-Event-ID replay, 15 s ping) | F05 live steps (AI-24; polling stays) |
| GET `/api/preferences/{session}` | `preferences` | `usePreferences` | `{session_id, preferences}` | chat memory panel (AI-25) |
| DELETE `/api/preferences/{session}/{key}` | `deletePreference` | `useDeletePreference` | `{session_id, key, deleted}` (audited) | chat memory panel (AI-25) |
| GET `/api/chat/{session}` | `chatHistory` | `useChatHistory` (once per session) | `ChatHistory` (session_id, busy, turns[turn, role, text, events, error?]) | AI-68 hydrate after reload/restart |
| POST `/api/chat/{session}/reset` | `chatReset` | `useChatReset` | `{reset: true}`; 409 while busy | AI-68 new chat |
| GET `/api/products/compare?query=&max_price=` | `compare` | `useCompare` | `Comparison` (claimed vs real discount, blocked merchants) | F06 |
| GET `/api/products/research?merchant_id=&product_id=&mandate_id=` | `research` | `useProductResearch` | `ProductResearch` (same or equivalent product at other shops) | F06 research dialog |
| GET `/api/categories` | `categories` | `useCategories` (Zod `CategoryList`, fallback headphones + accessories) | `[{id, label_ka, label_en}]` (union of the catalogs' categories, fixed labels) | F04 form categories |
| GET `/api/mandates/{id}` | `getMandate` | `useMandate` | `OpenMandate` | F04 |
| POST `/api/mandates` | `createMandate` | `useCreateMandate` | `OpenMandate` (draft) | F04 form fallback |
| POST `/api/mandates/{id}/confirm` | `confirmMandate` | `useConfirmMandate` | `OpenMandate` (active, `jwt`) | F04 sign |
| POST `/api/purchase` | `purchase` | `usePurchase` | `OrderView`; 409 `{error, step}` -> `ApiError.step` | F06 "buy without agent" fallback |
| GET `/api/orders` | `orders` | `useOrders` (3 s) | `OrderView[]` | F11 queue |
| GET `/api/orders/{id}` | `order` | `useOrder` (2 s until settled) | `OrderView` | F07, F08, F09, F10 |
| POST `/api/orders/{id}/approve` | `approve` | `useApprove` | `OrderView` | F08 |
| POST `/api/orders/{id}/deny` | `deny` | `useDeny` | `OrderView` | F08 |
| POST `/api/orders/{id}/refresh` | `refresh` | `useRefreshPayment` | `OrderView` | F09 "I paid" button |
| POST `/api/orders/{id}/confirm-ok` | `confirmOk` | `useConfirmOk` | `OrderView` | F10 "all good" |
| POST `/api/orders/{id}/photos` (multipart `files[]`, `complaint`) | `uploadPhotos` | `useUploadPhotos` | `PhotosResult` (order, verdict, action) | F10 |
| POST `/api/orders/{id}/offer` `{accept}` | `answerOffer` | `useAnswerOffer` | `OrderView` | F10 15% offer |
| POST `/api/orders/{id}/human` `{action, amount}` | `humanDecision` | `useHumanDecision` | `OrderView` | F11 |
| GET `/api/orders/{id}/inspection` | `inspection` | `useInspection` | `InspectionDetail` (verdict, samples, agreement, backup model) | F10 verdict badge |
| GET `/api/orders/{id}/cost` | - | - | `{order_id, calls, cost_usd, ...}` LLM cost estimate | not used by the UI yet |
| GET `/api/llm/usage?hours=` | `llmUsage` | `useLlmUsage` | `{since, hours, by[provider, model, purpose, calls, ok_calls, tokens, cost_usd, fallback_calls, p95_latency_ms], totals}` | audit page usage widget (AI-70) |
| GET `/api/chat/{session}/cost` | `chatCost` | `useChatCost` | `{session_id, calls, tokens_in, tokens_out, cost_usd}` | chat header (AI-70) |
| GET `/api/products/{merchant}/{product}` | `productDetail` | `useProductDetail` | typed fields + description only after the filter (`description_quarantined`) | comparison popover (AI-72) |
| GET `/api/products/{merchant}/promo/{promo}` | `promoDetail` | `usePromoDetail` | typed promo fields + text only after the filter | comparison popover (AI-72) |
| GET `/api/orders/{id}/bundle` | `bundle` | `useBundle` | `EvidenceBundle` (+ verification) | F11 detail |
| GET `/api/orders/{id}/verify` | `verifyEvidence` | `useVerifyEvidence` | `EvidenceVerification` (13 independent checks: signatures, hashes, amounts, mode, mandate limits, receipts, TBC extra, audit chain) | F11 detail (AI-44) |
| GET `/api/audit/head` | `auditHead` | - | `{seq, hash, checkpoint, anchors_ok, problem}` | F12 anchor (AI-48) |
| GET `/api/audit?order_id=&after_seq=&full=` | `audit` | `useAudit` (2 s, incremental), `useVerifyAudit` | `AuditPage` | F12 |
| POST `/api/admin/payments` `{enabled, reason}` (X-Admin-Token) | `paymentsSwitch` | `usePaymentsSwitch` | `PaymentsSwitch` (payments_enabled) | F11 kill switch |
| POST `/api/demo/reset` (X-Admin-Token) | `demoReset` | `useDemoReset` | `DemoResetResult` | F13 |
| POST `/api/demo/orders/{id}/deliver` `{damaged}` (X-Admin-Token) | `demoDeliver` | `useDemoDeliver` | `OrderView` | F10/F13 |
| POST `/api/demo/orders/{id}/fast-forward` `{timer}` (X-Admin-Token) | `fastForward` | `useFastForward` | `OrderView` | F13 (T11/T12) |
| GET `/ui/return?order=` | browser only | - | 303 to `FRONTEND_URL/?order=<id>` | F09: read `?order=` on load |
| POST `/payments/tbc/callback` | TBC only | - | 200 `{}`; status re-read with GET | backend only |
| GET `/` | browser only | - | fallback HTML page | - |
| GET `/api/me` (Bearer) | `api/me.ts` | - | `Profile` (created on first call) | account (platform plan section 4) |
| PATCH `/api/me` `{full_name, phone, locale, default_*}` (Bearer) | `api/me.ts` | - | `Profile` (role not writable) | /account/settings |
| GET `/api/me/dashboard` (Bearer) | `api/me.ts` | - | `{held_amount, spent_this_month, active_orders, orders_by_state, unread_notifications, open_disputes, open_tickets}` | /dashboard |
| POST `/api/me/claim` `{session_id}` (Bearer) | `api/me.ts` | - | `{mandates, orders, chats}` | after sign-in |
| GET `/api/me/orders?state=&cursor=&limit=` (Bearer) | `api/me.ts` | - | `{items: OrderView[], next_cursor}` | /orders |
| GET `/api/me/mandates?status=&cursor=` (Bearer) | `api/me.ts` | - | `{items: OpenMandate[], next_cursor}` | /mandates |
| GET `/api/me/conversations?cursor=` (Bearer) | `api/me.ts` | - | `{items: [{session_id, title, updated_at, message_count}], next_cursor}` | /conversations |
| GET `/api/me/export` (Bearer) | `api/me.ts` | - | JSON of every row I own (attachment) | /account/privacy |
| POST `/api/me/delete` (Bearer) | `api/me.ts` | - | 202 `DataRequest`; 409 while money is held | /account/privacy |
| GET/PUT `/api/me/consents` `{kind, version, granted}` (Bearer) | `api/me.ts` | - | `{items: Consent[]}` / `Consent` | /account/privacy |
| GET/POST `/api/me/addresses` (Bearer) | `api/me.ts` | - | `{items: Address[], next_cursor}` / 201 `Address` | /account/addresses |
| DELETE/PATCH `/api/me/addresses/{id}` (Bearer) | `api/me.ts` | - | 204 / `Address` | /account/addresses |
| POST `/api/me/addresses/{id}/default` (Bearer) | `api/me.ts` | - | `Address` | /account/addresses |
| GET/POST `/api/me/payment-methods` `{brand, last4, exp_month, exp_year}` (Bearer) | `api/me.ts` | - | `{items: PaymentMethod[]}` / 201; 422 on any 13-19 digit number | /account/payment-methods |
| DELETE `/api/me/payment-methods/{id}` (Bearer) | `api/me.ts` | - | 204 | /account/payment-methods |
| POST `/api/me/payment-methods/{id}/default` (Bearer) | `api/me.ts` | - | `PaymentMethod` | /account/payment-methods |
| GET `/api/me/notifications?unread=&cursor=` (Bearer) | `api/me.ts` | - | `{items: Notification[], next_cursor}` | /notifications |
| POST `/api/me/notifications/{id}/read` (Bearer) | `api/me.ts` | - | `Notification` | /notifications |
| POST `/api/me/notifications/read-all` (Bearer) | `api/me.ts` | - | `{updated}` | /notifications |
| GET/PUT `/api/me/notification-settings` `{items}` (Bearer) | `api/me.ts` | - | `{items: [{kind, channel, enabled}]}` (full matrix) | /account/notifications |
| GET/POST `/api/me/watchlist` `{merchant_id, product_id, target_price?}` (Bearer) | `api/me.ts` | - | `{items: WatchItem[]}` / 201 `WatchItem`; 409 duplicate | /watchlist |
| DELETE/PATCH `/api/me/watchlist/{id}` `{target_price}` (Bearer) | `api/me.ts` | - | 204 / `WatchItem` | /watchlist |
| GET/POST `/api/me/disputes` `{order_id, reason, description}` (Bearer) | `api/me.ts` | - | `{items: Dispute[]}` / 201 `Dispute`; 409 wrong state or already open | /disputes |
| GET `/api/me/disputes/{id}` (Bearer) | `api/me.ts` | - | `Dispute` | /disputes/:id |
| POST `/api/me/disputes/{id}/cancel` (Bearer) | `api/me.ts` | - | `Dispute`; 409 when already finished | /disputes/:id |
| GET/POST `/api/me/tickets` `{subject, category, body, order_id?}` (Bearer) | `api/me.ts` | - | `{items: Ticket[]}` / 201 `Ticket` | /support |
| GET `/api/me/tickets/{id}` (Bearer) | `api/me.ts` | - | `TicketDetail` (with messages) | /support/:id |
| POST `/api/me/tickets/{id}/messages` `{body}` (Bearer) | `api/me.ts` | - | 201 `TicketMessage`; 409 closed | /support/:id |
| POST `/api/me/tickets/{id}/close` (Bearer) | `api/me.ts` | - | `Ticket` | /support/:id |
| POST `/api/me/reviews` `{order_id, rating, comment?}` (Bearer) | `api/me.ts` | - | 201 `Review`; 409 not captured or already reviewed | /orders/:id |
| GET `/api/merchants` | `api/me.ts` | - | `[{merchant_id, name, local, trust, rating_avg, rating_count}]` | /merchants |
| GET `/api/merchants/{id}` | `api/me.ts` | - | the same + `reviews[]` | /merchants/:id |
| POST `/api/contact` `{email, subject, body}` | `api/me.ts` | - | 201 `{id, status}`; 429 rate limited | /contact |
| GET `/api/admin/users?q=&cursor=` (Bearer, operator) | `api/me.ts` | - | `{items: AdminUser[], next_cursor}` | /admin/users |
| POST `/api/admin/users/{id}/role` `{role}` (Bearer, operator) | `api/me.ts` | - | `AdminUser`; 409 own role | /admin/users |
| GET `/api/admin/disputes?status=` (Bearer, operator) | `api/me.ts` | - | `{items: AdminDispute[]}` | /admin/disputes |
| POST `/api/admin/disputes/{id}/status` `{status, note}` (Bearer, operator) | `api/me.ts` | - | `AdminDispute` (bookkeeping only) | /admin/disputes |
| GET `/api/admin/tickets?status=` (Bearer, operator) | `api/me.ts` | - | `{items: AdminTicket[]}` | /admin/tickets |
| GET `/api/admin/tickets/{id}` (Bearer, operator) | `api/me.ts` | - | `TicketDetail` | /admin/tickets |
| POST `/api/admin/tickets/{id}/messages` `{body}` (Bearer, operator) | `api/me.ts` | - | 201 `TicketMessage` | /admin/tickets |
| POST `/api/admin/tickets/{id}/status` `{status}` (Bearer, operator) | `api/me.ts` | - | `AdminTicket` | /admin/tickets |
| POST `/api/admin/reviews/{id}/hide` (Bearer, operator) | `api/me.ts` | - | `Review` | /merchants/:id (operator) |

Interactive reference: `http://localhost:8000/docs`, grouped by tag (health, agent, mandates, orders, audit, llm, admin, demo, payments, ui). `backend/tests/test_api_docs.py` fails when an `/api` route is missing from this table.

Operator token (AI-65): when the backend sets `ADMIN_TOKEN`, `/api/admin/*` and `/api/demo/*` need header `X-Admin-Token` (401 otherwise; `health.admin_open` is false). On a 401 from those routes the client asks the operator for the token (dialog), keeps it in `sessionStorage` only and retries once. `/api/orders/{id}/human` stays open (human console).

Error bodies: `ServiceError` -> `{"error": "<Georgian>"}`, `HTTPException` -> `{"detail": "..."}`, 422 -> `{"detail": [{msg}]}`. The client turns every one into `ApiError(kind, status, message, step?)`; mutations toast `message` through the global `MutationCache`.

## 3. Findings (ClickUp text vs backend reality)

| # | Severity | Finding | Fixed in |
| --- | --- | --- | --- |
| G1 | High | F08 says `POST /approve|reject`; backend route is `/deny`. | F08 plan, ClickUp F08 updated |
| G2 | High | F12 says `GET /api/audit/verify`; backend has `GET /api/audit?full=true` (re-hashes the chain) and `chain_ok` on every poll. | F12 plan, `useVerifyAudit` |
| G3 | High | F11 assumes a review-queue endpoint; there is none. The queue is `GET /api/orders` filtered client-side: `HUMAN_REVIEW`, `APPROVAL_PENDING`, and any order with `warning != null` (TBC completion/cancel failed). | F11 plan |
| G4 | Medium | F03 says errors are problem+json. That is TBC's format (backend side); the orchestrator returns `{"error"}` / `{"detail"}`. | F03 (done) |
| G5 | Medium | F04 lists an "item request" field; `MandateTerms` has none. The request text goes to the agent via chat; the mandate holds `description_ka`. | F04 plan |
| G6 | Medium | F05: steps poll 1 s (backend docstring), not 2 s. `POST /api/chat` blocks until the agent finishes; steps arrive through the separate poll. Chat is 503 when `LLM_PROVIDER=mock`: the UI must fall back to the mandate form + comparison "buy" button (F04/F06). | F05 plan |
| G7 | Medium | F10: photos are refused unless the order is HELD or INSPECTING and has no pending offer; "not delivered" is a fraud signal. The demo needs `deliver` first (F13 button or inline demo button). | F10 plan |
| G8 | Low | F09: TBC page redirects to `/ui/return` then to `FRONTEND_URL/?order=<id>`; the app must pick up `?order=` and select that order. | F09 plan |
| G9 | Low | `tsc` would reject `node:fs` in tests under `tsconfig.app.json`; tests now have `tsconfig.test.json`. | F03 (done) |
| G10 | Info | Prettier has no config file: it formats with defaults (double quotes, semicolons). shadcn files follow that already; keep it. | - |

## 4. Order of work

Design gates visual work (global design workflow: grill -> 3 prototype directions -> pick). Logic-only tasks go first so nothing waits on design.

| Order | Task | Needs | Checkpoint |
| --- | --- | --- | --- |
| 1 | F03 API layer | - | **done** |
| 2 | F01 App shell | F03 | **done** |
| 3 | F02 Georgian text | F01 | **done** |
| 4 | F04 Mandate | F01-F03 | **done** |
| 5 | F05 Chat + live steps | F04 | **done** (live run needs `LLM_API_KEY`) |
| 6 | F07 Policy panel | F03 | **done** |
| 7 | F08 Approval dialog | F07 | **done** |
| 8 | F09 Payment timeline | F08 | **done** (Checkpoint A verified in browser) |
| 9 | F06 Comparison | F03 | **done** |
| 10 | F10 Photos + verdict + offer | F09 | **done** (Checkpoint B verified in browser) |
| 11 | F11 Human console | F10 | **done** |
| 12 | F12 Audit view | F03 | **done** |
| 13 | F13 Demo controls | F09 | **done** (reset not clicked in browser: it switches the DB schema) |
| 14 | F15 States, responsive, a11y | all | freeze |
| 15 | F14 Motion | design DS09 | cut first |
| 16 | F16 Recording | all | after freeze |

Cut order if late: F14 motion, F06 fancy layout (keep the table), F13 scenario prompts. Never cut: F07, F08, F11, F12.

## 5. Global constraints (every task)

- Call `/api/...` only through `src/api` (never `fetch` in components). No Supabase client, no secrets in the bundle.
- shadcn components first (`@/components/ui`), then compose. Tailwind tokens from `src/index.css`, no raw hex in components.
- Server state: TanStack Query hooks from `src/api/hooks.ts`. UI-only state: `useUi` (`src/store/ui.ts`). Forms: React Hook Form + Zod resolver.
- UI text: bilingual. Strings in `src/i18n/ka.ts` + `en.ts` (same keys), read with `useT()`, rendered with `<T>`; money/dates with `formatGel(n, locale)` / `formatDay(iso, locale)`. Georgian is Mkhedruli in Google Sans. Backend Georgian text (`*_ka`, errors) renders with `<Ka>` in both modes. Plan files written before this still say `S.` / `strings.ts`: read those as `t.` from `useT()`.
- GSAP only through `useGSAP` with scope; reduced motion respected.
- Before every merge into `main`: `npm run build`, `npm run lint`, `npm test` green.
- Commits unsigned: `git -c commit.gpgsign=false commit`.

## 6. Functional review and optimization (2026-12-05)

Independent read-only review of `frontend/src` against the backend, then fixes. Verified in the browser against the running stack (emulator, mock LLM) and with `LIVE_API=1` contract tests.

| # | Severity | Finding | Fix |
| --- | --- | --- | --- |
| R1 | High | Review console: the 3 s poll re-sorts the queue, so an open confirm dialog could act on a different order | Selection pinned; the dialog snapshots `{orderId, action, amount}` when opened; Confirm disabled unless that order is still `HUMAN_REVIEW` |
| R2 | Medium | After a demo reset the backend restarts its sequences (`ORD-1001` again): stored ids silently pointed at new objects; audit polling with an old `after_seq` froze | Ids carry a `created_at` stamp and are dropped when it changes (or on 404); audit polls from `last_seq - 1` and starts over if our last entry (seq + hash) is gone; store synced across tabs (`storage` event) |
| R3 | Medium | Buying while money was held replaced the held order on screen with a P10 denial | Buy disabled while the current order is not settled; a denial never replaces an order still in flight (toast with the reasons instead) |
| R4 | Medium | A poll started before a mutation could overwrite its result and re-enable a button for 2 s | `cancelQueries` before writing mutation results; evidence bundle invalidated too |
| R5 | Medium | Chat transcript lost on navigation; reply dropped if it arrived after leaving the page | Transcript in the persisted UI store, appended in the hook; "busy" from `useIsMutating` so it survives remounts |
| R6 | Medium | "Re-check" in the flagged queue does nothing outside `PAYMENT_CREATED` | Shown only there; otherwise a link to the order's audit trail. A retry path for failed completion/cancel needs a backend endpoint (Nika) |
| R7 | Low | Upload accepted types/counts the backend refuses (415/413 after upload) | `photo-rules.ts` mirrors `MAX_PHOTO_BYTES`, `MAX_PHOTO_FILES`, `PHOTO_TYPES`; `accept` narrowed |
| R8 | Low | Panel state (reporting flag, approval error) leaked to the next order | Panels keyed by order id |
| R9 | Low | "Verify chain" replaced the list with one capped page and showed a misleading count | Full-chain result shown on its own (status + time); polled list untouched |
| R10 | Low | Partial amount could be NaN | Guarded; button disabled unless `0 < amount < total` |
| R11 | Low | `approval_url` used as `href` unchecked | `safeHttpUrl()` (http/https only) |

Performance and security:
- Route-level code splitting (review, audit) and a lazy mandate form; vendor chunks (`react`, `data`, `ui`). App chunk 759 kB -> 50 kB (14 kB gzip); no size warning.
- One request per 2 s for the current order no matter how many components show it; health every 10 s; steps poll only while a chat message runs; polling pauses in hidden tabs.
- Production build injects a CSP (`script-src 'self'`, fonts from Google only, `connect-src` = self + API origin) and a referrer policy; verified the built app runs with zero CSP violations.
- Removed unused `@supabase/supabase-js`; `shadcn` CLI moved to devDependencies. No secrets in the bundle (only `VITE_API_BASE_URL`).
