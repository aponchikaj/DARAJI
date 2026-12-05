# Production platform plan: users, pages, schema, API (2026-12-06)

Goal: turn the single-page MVP into a product with user accounts and the pages a buyer, and the
operator who backs them up, expect from a paid escrow-shopping service. Functionality only; the
design session styles everything later.

## 1. Research: what pages a professional product needs

Reference products, and what users expect from each:
- **Escrow services** (Escrow.com, PayPal buyer protection): a transaction list with status, a
  per-transaction timeline, a dispute flow, and a public explainer of how protection works.
- **Marketplaces** (Amazon, Etsy, Glovo): an order history with filters, order detail, an address
  book, saved payment methods, a wishlist with price alerts, seller pages with ratings, a help
  center and support tickets, a notifications center.
- **Fintech apps** (TBC/BoG apps, Klarna, Revolut): a dashboard summary (money held, spent this
  month), spending limits, a security page, privacy controls (data export, account deletion),
  consents, and a status page.
- **AI agents** (ChatGPT, Perplexity Shopping, Klarna AI): a conversation list, standing
  instructions (our mandates), and transparency pages (what the AI can and cannot do).

Pages already owned by the design session (not touched here): `/`, `/how-it-works`, `/ai`,
`/rules`, `/test`, `/terms`, `/privacy`, `/signup`, `/login`, `/forgot-password`,
`/reset-password`, `/account`, `/account/settings`, `/review`, `/audit`.

New pages:

| Area | Route | Purpose |
|---|---|---|
| App | `/dashboard` | Money held now, spent this month, active orders, unread notifications, quick links |
| App | `/orders`, `/orders/:id` | My orders with state filter; detail = timeline, photos, evidence link, dispute button |
| App | `/mandates` | My spending rules (mandates): active / closed, limits, deadline |
| App | `/conversations` | My past agent chats, open one in the workspace |
| App | `/watchlist` | Saved products with a target price (price alert) |
| App | `/notifications` | Notification center, mark read |
| App | `/disputes`, `/disputes/:id` | My claims about a delivery and their outcome |
| App | `/support`, `/support/new`, `/support/:id` | Support tickets with a message thread |
| Account | `/account/addresses` | Address book, default address |
| Account | `/account/payment-methods` | Saved cards (masked metadata only), default card |
| Account | `/account/notifications` | Which notifications I get, per channel |
| Account | `/account/privacy` | Consents, export my data (JSON), request account deletion |
| Public | `/merchants`, `/merchants/:id` | Shop directory with trust stats and buyer reviews |
| Public | `/pricing` | Fees (free during beta), limits |
| Public | `/buyer-protection` | How the hold, inspection, refund and dispute work |
| Public | `/help` | FAQ (bilingual, static) |
| Public | `/contact` | Contact form (creates a ticket when signed in) |
| Public | `/about` | Team, hackathon, mission |
| Public | `/status` | Live status from `/api/health` |
| Operator | `/admin/users` | Users list, role change |
| Operator | `/admin/disputes` | Dispute queue, resolve (resolution still goes through the Policy engine) |
| Operator | `/admin/tickets` | Support queue, reply |

## 2. Identity and security model

- Supabase Auth issues the session (browser, publishable key). The browser sends
  `Authorization: Bearer <access_token>` to `/api/*`.
- The backend verifies the token itself: ES256 against the project JWKS
  (`{SUPABASE_URL}/auth/v1/.well-known/jwks.json`, cached), `aud = authenticated`, `exp`,
  `iss = {SUPABASE_URL}/auth/v1`. The user id is the `sub` claim (uuid).
- **The role comes from `profiles.role` in our database, never from `user_metadata`**: users can
  edit their own `user_metadata`. Operators are promoted by an operator or by SQL.
- Every new table lives in the RLS-locked `daraji` schema with no rights for anon/authenticated.
  Only the backend reads and writes it; ownership is enforced in SQL (`where user_id = %s`).
- Nothing here moves money. A dispute is a request; the refund or capture still goes through the
  existing human console and the Policy engine (`/api/orders/{id}/human-*`), audit actor `human`.
- Payment methods store masked metadata only (brand, last4, expiry, provider token reference).
  A full card number is rejected by a CHECK constraint.
- Anonymous demo use keeps working: chats, mandates and orders without a user stay as before.
  A signed-in user can claim the anonymous session they just used (`POST /api/me/claim`).

## 3. Schema (migrations, steps 140-200)

All tables are created per schema through `daraji_admin.schema_steps` (template `%1$I`), with RLS
on and anon/authenticated revoked, like every existing table. Ids are `uuid default gen_random_uuid()`
unless noted. Every table has `created_at timestamptz not null default now()`; mutable tables
have `updated_at`.

| Step | Table / change | Columns (key ones) |
|---|---|---|
| 140 | `profiles` | `user_id uuid pk`, `email text`, `full_name text`, `phone text`, `locale text check in (ka,en)`, `role text check in (user,operator) default user`, `default_max_amount numeric(12,2)`, `default_auto_approve_limit`, `default_auto_refund_limit`, `deleted_at timestamptz` |
| 140 | ownership columns | `user_id uuid null` on `mandates`, `orders`, `chat_sessions`; partial indexes `where user_id is not null` |
| 150 | `addresses` | `id`, `user_id`, `label`, `recipient`, `phone`, `city`, `line1`, `line2`, `postal_code`, `is_default bool`; unique partial index one default per user |
| 150 | `payment_methods` | `id`, `user_id`, `provider text check in (tbc)`, `brand`, `last4 char(4) check ~ '^[0-9]{4}$'`, `exp_month 1-12`, `exp_year`, `token_ref text null`, `is_default`; one default per user |
| 160 | `notifications` | `id`, `user_id`, `kind` (order_update, approval_needed, inspection_result, dispute_update, price_alert, support_reply, system), `title`, `body`, `order_id null`, `link text null`, `read_at null`; index `(user_id, created_at desc)`, partial unread index |
| 160 | `notification_settings` | pk `(user_id, kind, channel)`, `channel in (in_app, email)`, `enabled bool` |
| 170 | `watchlist` | `id`, `user_id`, `merchant_id`, `product_id`, `title`, `target_price numeric null`, `last_price numeric null`, `notified_at null`; unique `(user_id, merchant_id, product_id)` |
| 180 | `disputes` | `id`, `order_id fk orders`, `user_id`, `reason in (not_delivered, damaged, wrong_item, not_as_described, other)`, `description text <= 2000`, `status in (open, under_review, resolved_refund, resolved_partial, resolved_capture, rejected, cancelled)`, `resolution_note`, `resolved_by uuid null`, `resolved_at`; one open dispute per order (partial unique) |
| 180 | `support_tickets` | `id`, `user_id null`, `email`, `subject`, `category in (order, payment, account, bug, other)`, `order_id null`, `status in (open, waiting_user, waiting_support, closed)`, `priority` |
| 180 | `ticket_messages` | `id`, `ticket_id fk`, `author_user_id null`, `author_role in (user, operator)`, `body <= 4000` |
| 190 | `merchant_reviews` | `id`, `merchant_id`, `order_id unique fk`, `user_id`, `rating 1-5`, `comment <= 1000`, `hidden bool default false` |
| 200 | `consents` | pk `(user_id, kind, version)`, `kind in (terms, privacy, marketing)`, `granted bool`, `ip text null` |
| 200 | `data_requests` | `id`, `user_id`, `kind in (export, delete)`, `status in (pending, done, rejected)`, `done_at` |

## 4. API contract (`/api/*`, JSON)

Auth: endpoints under `/api/me*` and `/api/admin/*` (except the existing admin token ones) need a
valid Bearer token: missing/invalid -> 401, wrong role -> 403. Errors keep the existing
problem+json shape. Lists return `{"items": [...], "next_cursor": string | null}` with cursor
paging (`?cursor=&limit=`, limit <= 100).

Account
- `GET /api/me` -> profile `{user_id, email, full_name, phone, locale, role, default_max_amount, default_auto_approve_limit, default_auto_refund_limit, created_at}` (created on first call)
- `PATCH /api/me` <- any of `{full_name, phone, locale, default_*}`; role is not writable here
- `GET /api/me/dashboard` -> `{held_amount, spent_this_month, active_orders, orders_by_state: {state: n}, unread_notifications, open_disputes, open_tickets}`
- `POST /api/me/claim` <- `{session_id}` -> `{mandates: n, orders: n, chats: n}` links anonymous rows of that session to me (only rows with no owner)
- `GET /api/me/orders?state=&cursor=` -> my orders (same `OrderView` shape as `/api/orders/{id}`)
- `GET /api/me/mandates` -> my mandates; `GET /api/me/conversations` -> `{session_id, title, updated_at, message_count}[]`
- `GET /api/me/export` -> JSON with every row I own; records a `data_requests` export row
- `POST /api/me/delete` -> records a delete request (status pending); 409 if an order still holds money

Addresses and payment methods
- `GET|POST /api/me/addresses`, `PATCH|DELETE /api/me/addresses/{id}`, `POST /api/me/addresses/{id}/default`
- `GET|POST /api/me/payment-methods` (`{brand, last4, exp_month, exp_year}`; a 13-19 digit number anywhere -> 422), `DELETE /api/me/payment-methods/{id}`, `POST /api/me/payment-methods/{id}/default`

Notifications
- `GET /api/me/notifications?unread=true&cursor=`, `POST /api/me/notifications/{id}/read`, `POST /api/me/notifications/read-all`
- `GET|PUT /api/me/notification-settings` -> `{items: [{kind, channel, enabled}]}`
- The backend creates notifications for an owned order when it changes state (approval needed, held, inspection result, captured, released, human review).

Watchlist
- `GET|POST /api/me/watchlist` (`{merchant_id, product_id, target_price?}`; title and price filled from the merchant catalog), `PATCH|DELETE /api/me/watchlist/{id}`

Disputes
- `GET /api/me/disputes`, `POST /api/me/disputes` <- `{order_id, reason, description}` (only my order, only in HELD/INSPECTING/HUMAN_REVIEW/CAPTURED/PARTIAL_CAPTURED; audit entry `dispute_opened`), `GET /api/me/disputes/{id}`, `POST /api/me/disputes/{id}/cancel`

Support
- `GET|POST /api/me/tickets` (`{subject, category, body, order_id?}`), `GET /api/me/tickets/{id}` (with messages), `POST /api/me/tickets/{id}/messages`, `POST /api/me/tickets/{id}/close`
- `POST /api/contact` (public, rate limited) <- `{email, subject, body}`

Merchants (public)
- `GET /api/merchants` -> `{merchant_id, name, local, trust: {orders, blocked_injections, fake_discounts, fake_stock}, rating_avg, rating_count}[]`
- `GET /api/merchants/{id}` -> the same plus recent visible reviews
- `POST /api/me/reviews` <- `{order_id, rating, comment?}` (my order, CAPTURED or PARTIAL_CAPTURED, one per order)

Operator (role operator from `profiles`)
- `GET /api/admin/users?q=&cursor=`, `POST /api/admin/users/{id}/role` <- `{role}`
- `GET /api/admin/disputes?status=`, `POST /api/admin/disputes/{id}/status` <- `{status, note}` (bookkeeping only; money actions stay on the existing human console)
- `GET /api/admin/tickets?status=`, `POST /api/admin/tickets/{id}/messages`, `POST /api/admin/tickets/{id}/status`
- `POST /api/admin/reviews/{id}/hide`

## 5. Code layout

Backend (`backend/src/daraji_backend/`):
- `users/auth.py`: JWKS client (cached), `current_user` / `optional_user` / `require_operator` dependencies
- `users/repo.py`: SQL for the new tables (psycopg, same connection and style as `orchestrator/db.py`)
- `users/models.py`: pydantic v2 request/response models (separate from the frozen `contracts.py`)
- `users/routes.py`, `users/admin_routes.py`, `users/public_routes.py`: `APIRouter`s mounted in `create_app`
- `users/notify.py`: turns order state changes into notifications (called from the service)

Frontend (`frontend/src/`): `pages/app/*`, `pages/account/*`, `pages/public/*`, `pages/admin/*`;
`api/me.ts` (endpoints + Zod schemas + hooks, Bearer token from the Supabase session);
strings in new `i18n/app.ka.ts` / `app.en.ts` (same keys); routes added as lazy routes.

## 6. Out of scope here
- Email delivery (the `email` channel is stored; sending needs an email provider key).
- Real card tokenization (needs TBC recurring payments; we store masked metadata only).
- Visual design of the new pages.
