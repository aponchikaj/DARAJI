# DARAJI database

PostgreSQL 17 on Supabase. Local: `supabase start`. Hosted: direct connection or session pooler (port 5432).
The schema is owned by `supabase/migrations/`; the backend calls `daraji_admin.install_schema('<schema>')` at startup
and never runs DDL itself.

## Schemas

| Schema | What | Exposed by Supabase API |
| --- | --- | --- |
| `daraji` | live app data (`DB_SCHEMA`) | no |
| `daraji_r<timestamp>` | one per demo reset (`YYYYMMDDHHMMSS` + microseconds); old ones keep their data and audit chain | no |
| `daraji_admin` | step registry (`schema_steps`, `installed_steps`), `install_schema()`, `upgrade_all()`, `order_transitions`, `check_order_transition()` | no |
| `t_<hex>` | one per backend test, dropped afterwards | no |
| `public` | empty on purpose | yes (Supabase default) |

The active schema after a demo reset is remembered in `backend/data/active_schema`, so a restart keeps it.

## How a schema gets its tables

Each migration inserts numbered DDL templates into `daraji_admin.schema_steps` (`%1$I` = target schema) and ends
with `select daraji_admin.upgrade_all();`.

- `install_schema(target)` checks the name (`^[a-z_][a-z0-9_]{0,62}$`), takes an advisory lock, creates the schema
  if needed and applies every step not yet recorded in `daraji_admin.installed_steps` for that schema.
- `installed_steps` stores the schema's oid: a schema that was dropped and re-created gets a fresh install.
- `upgrade_all()` re-runs `install_schema` for every schema already installed, so a new migration reaches `daraji`,
  every `daraji_r...` schema and any open test schema.

| Step | Name | Migration file |
| --- | --- | --- |
| 10 | `core_tables` | `20261205164149_daraji_admin_and_core.sql` |
| 20 | `audit_log` | `20261205164149_daraji_admin_and_core.sql` |
| 25 | `audit_chain_link` | `20261205165052_audit_chain_link.sql` |
| 30 | `order_guards` | `20261205165221_order_guards.sql` |
| 40 | `lockdown` | `20261205165436_lockdown.sql` |
| 50 | `audit_append_fn` | `20261205170820_audit_append_function.sql` |
| 60 | `pin_function_search_path` | `20261205171116_pin_function_search_path.sql` |
| 70 | `llm_calls` | `20261205190000_llm_calls.sql` |
| 80 | `chat_sessions` | `20261206120000_chat_sessions.sql` |
| 90 | `product_index` | `20261206130000_retrieval_index.sql` |
| 95 | `kb_chunk` | `20261206130000_retrieval_index.sql` |
| 100 | `user_preferences` | `20261206140000_user_preferences.sql` |
| 110 | `photos_phash` | `20261206150000_photos_phash.sql` |
| 120 | `audit_checkpoints` | `20261206163000_audit_checkpoints.sql` |
| 130 | `query_indexes` | `20261206180000_query_indexes.sql` |
| 140 | `profiles_and_ownership` | `20261206190000_user_platform.sql` |
| 150 | `addresses_payment_methods` | `20261206190000_user_platform.sql` |
| 160 | `notifications` | `20261206190000_user_platform.sql` |
| 170 | `watchlist` | `20261206190000_user_platform.sql` |
| 180 | `disputes_support` | `20261206190000_user_platform.sql` |
| 190 | `merchant_reviews` | `20261206190000_user_platform.sql` |
| 200 | `consents_data_requests` | `20261206190000_user_platform.sql` |

`supabase/seed.sql` is intentionally empty: app tables appear when the backend starts.

## Diagram

```mermaid
erDiagram
    mandates ||--o{ orders : "has"
    orders ||--o{ photos : "has"
    orders ||--o{ audit_log : "logged in (order_id, no FK)"
    orders ||--o{ llm_calls : "costed in (order_id, no FK)"
    profiles ||--o{ mandates : "owns (user_id, nullable)"
    profiles ||--o{ orders : "owns (user_id, nullable)"
    profiles ||--o{ chat_sessions : "owns (user_id, nullable)"
    profiles ||--o{ addresses : "has"
    profiles ||--o{ payment_methods : "has"
    profiles ||--o{ notifications : "receives"
    profiles ||--o{ notification_settings : "chooses"
    profiles ||--o{ watchlist : "saves"
    profiles ||--o{ disputes : "opens"
    orders ||--o{ disputes : "about"
    profiles ||--o{ support_tickets : "opens (nullable)"
    support_tickets ||--o{ ticket_messages : "has"
    orders ||--o| merchant_reviews : "reviewed once"
    profiles ||--o{ consents : "gives"
    profiles ||--o{ data_requests : "asks"
    mandates {
        text mandate_id PK "MND-1001..."
        text status "draft | active | closed"
        jsonb data "OpenMandate (contracts.py)"
        uuid user_id FK "profiles, nullable = anonymous (step 140)"
        timestamptz created_at
        timestamptz updated_at
    }
    orders {
        text order_id PK "ORD-1001..."
        text mandate_id FK "on delete restrict"
        text state "12 OrderState values"
        text pay_id UK "TBC payId, nullable"
        jsonb data "Order (contracts.py)"
        timestamptz spend_at "payment_created_at else created_at (trigger, V1 window)"
        uuid user_id FK "profiles, nullable; copied from the mandate on insert (trigger)"
        timestamptz created_at
        timestamptz updated_at
    }
    photos {
        bigint photo_id PK "identity"
        text order_id FK "on delete restrict"
        text sha256 "duplicate-photo check"
        text path "file path or cloudinary:<public_id>.<format>"
        text phash "64-bit dHash hex, nullable (near-duplicate check)"
        timestamptz created_at
    }
    audit_log {
        bigint seq PK "identity"
        text ts "hashed as text"
        text order_id "nullable"
        text actor
        text action
        text detail "canonical JSON, hashed as text"
        text prev_hash "64 hex"
        text hash UK "64 hex"
    }
    audit_checkpoints {
        bigint seq PK "audit_log.seq of the anchored head (no FK)"
        text head_hash "64 hex, audit_log.hash at seq"
        text signed_at "ISO UTC"
        text signature "ES256 JWT, payments key"
    }
    llm_calls {
        bigint call_id PK "identity"
        timestamptz created_at
        text provider "gemini, groq, anthropic"
        text model
        text kind "chat or json"
        text purpose "shopper, inspector, classifier"
        text session_id "nullable"
        text order_id "nullable, no FK"
        int tokens_in "incl. cached"
        int tokens_out "incl. thinking"
        int tokens_cached
        int tokens_thought
        int latency_ms
        text finish_reason
        boolean ok
        text error_kind "nullable"
        boolean fallback "answered by the backup"
        text prompt_sha "nullable"
        numeric cost_usd "estimate, nullable"
    }
    chat_sessions {
        text session_id PK "1-128 chars, UI session id"
        jsonb data "Session snapshot: message blocks, mandate_id, checkouts, turn_log (agent/session_store.py)"
        uuid user_id FK "profiles, nullable = anonymous"
        timestamptz created_at
        timestamptz updated_at
    }
    user_preferences {
        text session_id PK "with key; chat session id (no user auth)"
        text key PK "CHECK: budget_default, preferred_brands, preferred_colors, delivery_city, language"
        jsonb value "string, number or array (agent/memory.py validators)"
        int source_turn "nullable"
        timestamptz updated_at
    }
    product_index {
        text merchant_id PK "with product_id"
        text product_id PK
        text name "typed field"
        text category
        text color "nullable"
        text model "nullable"
        numeric price
        text search_text "name category color model tags, max 400; GIN trigram"
        halfvec embedding "768 dims, nullable (extensions.halfvec)"
        text embedding_model "null iff embedding is null"
        int dims "768"
        timestamptz indexed_at
    }
    kb_chunk {
        text chunk_id PK "a-z0-9-, 3-60 chars"
        text doc_id "docs/kb/<doc_id>.md"
        text lang "ka or en"
        text title
        text body "max 1500"
        text source "URL or repo path"
        boolean verified
        text search_text "GIN trigram"
        halfvec embedding "768 dims, nullable"
        text embedding_model
        int dims "768"
        timestamptz indexed_at
    }
    profiles {
        uuid user_id PK "Supabase Auth sub"
        text email "from the token, nullable"
        text full_name "nullable"
        text phone "nullable, CHECK pattern"
        text locale "ka | en"
        text role "user | operator (never from the token)"
        numeric default_max_amount "nullable"
        numeric default_auto_approve_limit "nullable"
        numeric default_auto_refund_limit "nullable"
        timestamptz deleted_at "nullable"
        timestamptz created_at
        timestamptz updated_at
    }
    addresses {
        uuid id PK
        uuid user_id FK "on delete cascade"
        text label "nullable"
        text recipient
        text phone "nullable"
        text city
        text line1
        text line2 "nullable"
        text postal_code "nullable"
        boolean is_default "one per user"
        timestamptz created_at
        timestamptz updated_at
    }
    payment_methods {
        uuid id PK
        uuid user_id FK "on delete cascade"
        text provider "tbc"
        text brand "letters only"
        char last4 "4 digits"
        smallint exp_month "1-12"
        smallint exp_year "2000-2100"
        text token_ref "nullable, never a card number"
        boolean is_default "one per user"
        timestamptz created_at
        timestamptz updated_at
    }
    notifications {
        uuid id PK
        uuid user_id FK "on delete cascade"
        text kind "7 kinds"
        text title
        text body
        text order_id FK "nullable, on delete set null"
        text link "nullable, in-app path"
        timestamptz read_at "nullable"
        timestamptz created_at
    }
    notification_settings {
        uuid user_id PK "with kind, channel"
        text kind PK
        text channel PK "in_app | email"
        boolean enabled
        timestamptz updated_at
    }
    watchlist {
        uuid id PK
        uuid user_id FK "unique with merchant_id, product_id"
        text merchant_id
        text product_id
        text title "catalog name after the injection filter"
        numeric target_price "nullable"
        numeric last_price "nullable"
        timestamptz notified_at "nullable"
        timestamptz created_at
        timestamptz updated_at
    }
    disputes {
        uuid id PK
        text order_id FK "on delete restrict"
        uuid user_id FK "on delete restrict"
        text reason "5 reasons"
        text description "max 2000"
        text status "7 statuses"
        text resolution_note "nullable"
        uuid resolved_by "operator, nullable"
        timestamptz resolved_at "set iff resolved_* or rejected"
        timestamptz created_at
        timestamptz updated_at
    }
    support_tickets {
        uuid id PK
        uuid user_id FK "nullable (contact form), on delete set null"
        text email "nullable; user_id or email required"
        text subject
        text category "order | payment | account | bug | other"
        text order_id FK "nullable"
        text status "open | waiting_user | waiting_support | closed"
        text priority "low | normal | high | urgent"
        timestamptz created_at
        timestamptz updated_at
    }
    ticket_messages {
        uuid id PK
        uuid ticket_id FK "on delete cascade"
        uuid author_user_id "nullable"
        text author_role "user | operator"
        text body "max 4000"
        timestamptz created_at
    }
    merchant_reviews {
        uuid id PK
        text merchant_id
        text order_id FK "unique: one review per order"
        uuid user_id FK
        smallint rating "1-5"
        text comment "nullable, max 1000"
        boolean hidden "operator moderation"
        timestamptz created_at
        timestamptz updated_at
    }
    consents {
        uuid user_id PK "with kind, version"
        text kind PK "terms | privacy | marketing"
        text version PK
        boolean granted
        text ip "nullable"
        timestamptz created_at
        timestamptz updated_at
    }
    data_requests {
        uuid id PK
        uuid user_id FK
        text kind "export | delete"
        text status "pending | done | rejected"
        timestamptz done_at "set iff not pending"
        timestamptz created_at
    }
```

`product_index` and `kb_chunk` (AI-33, AI-35) are retrieval caches, rebuilt from the merchant catalogs and
`docs/kb/*.md` by `retrieval/index.py:rebuild_indexes` (startup and demo reset when `SEARCH_MODE=hybrid`).
`product_index` has no column for merchant description or promo text. pgvector and pg_trgm live in the
`extensions` schema; queries qualify them (`OPERATOR(extensions.<=>)`, `extensions.similarity`). No HNSW index:
a few hundred rows are scanned exactly.

`audit_checkpoints` (AI-48) anchors the audit chain head: each row says "entry `seq` with hash `head_hash`
existed", signed with the payments key. `audit/log.py:verify_checkpoints` re-checks the signature and that
`audit_log` still holds that row with that hash, so a cut tail (`tail truncated`) or rewritten row
(`history rewritten`) is detected although the shorter chain still verifies. No FK (a truncated tail must not
cascade). The key is on the same host: publishing the head hash elsewhere is the real anchor.

`chat_sessions` (AI-20) has no foreign key: a chat exists before its mandate. It stores provider-neutral message
blocks only (never Gemini raw Content / thought signatures, never keys); checkout JWTs are kept because
`request_purchase` needs them after a restart. `POST /api/chat/{id}/reset` deletes the row; demo reset switches
schema, so old rows stay with the old schema. Rows are not deleted on the in-memory idle TTL.

`user_preferences` (AI-25) holds only what the user explicitly stated: the Shopper's `remember_preference` stores a
value only when its quote appears in the user's current message; keys are allowlisted by a CHECK, values are
screened (no 6+ digit runs, no card/bank words, injection filter). Never merchant text or payment data.
`GET /api/preferences/{session_id}` lists, `DELETE /api/preferences/{session_id}/{key}` deletes (audited).

The user platform tables (steps 140-200, `docs/plans/platform/production-plan.md`) belong to signed-in users.
Supabase Auth issues the session; the backend verifies the access token (ES256, JWKS, `aud`, `iss`, `exp`,
`users/auth.py`) and creates the `profiles` row on the first authenticated call. The role is read from
`profiles.role`, never from the token. Every per-user query carries `user_id = <sub>` (`users/repo.py`), so another
user's row is answered with 404. `mandates`, `orders` and `chat_sessions` got a nullable `user_id`: null keeps the
anonymous demo flow exactly as before; a signed-in chat or `POST /api/mandates` links its rows, and
`POST /api/me/claim` links an anonymous session's chat, mandates and orders (only rows with no owner). A new order
takes its mandate's owner (trigger `orders_inherit_owner`). Nothing in these tables moves money: a dispute is
bookkeeping plus an audit entry (`dispute_opened`, `dispute_cancelled`, `dispute_status`); refunds and captures stay
on the human console through the Policy engine. Notifications are written after an owned order's state change
commits (`users/notify.py`, called from `Daraji._move`); a failed insert is audited (`notify_failed`) and never undoes
the state change. Operators are promoted by an operator (`POST /api/admin/users/{id}/role`, audited
`role_changed`) or by SQL. Note: a demo reset moves to a new schema, so profiles (and operator roles) start empty
there; the next authenticated call recreates the profile as `user`.

Sequences per schema: `mandate_seq`, `order_seq` (both start at 1001).

Indexes besides primary keys and unique constraints:

| Index | Columns | Why |
| --- | --- | --- |
| `orders_mandate` | `orders (mandate_id)` | FK lookups, orders per mandate |
| `orders_state` | `orders (state)` | lists by state (timers, demo reset) |
| `orders_one_active_payment` | `orders (mandate_id)` partial, unique | P10 (see rules) |
| `orders_one_open_checkout` | `orders (mandate_id)` partial, unique | one open checkout (see rules) |
| `photos_order` | `photos (order_id, photo_id)` | FK, photos of one order in upload order |
| `photos_sha` | `photos (sha256)` | same photo on another order (fraud signal) |
| `audit_log_order_seq` | `audit_log (order_id, seq)` | audit entries of one order in chain order |
| `orders_spend_at` | `orders (spend_at)` partial: `PAYMENT_CREATED`, `HELD`, `INSPECTING`, `HUMAN_REVIEW`, `CAPTURED`, `PARTIAL_CAPTURED` | V1 velocity sums of the last hour/day (`DB.recent_spend`) |
| `orders_checkout_key` | `orders ((data->>'merchant_id'), (data->>'checkout_id'))` partial: not `DENIED`/`PAYMENT_FAILED` | checkout replay guard (`DB.checkout_in_use`) |
| `audit_log_action_seq` | `audit_log (action, seq)` | trust scan: `reserve_failed`/`decision` entries in a seq window (`research.trust_from_audit`) |
| `mandates_user`, `orders_user` | `(user_id, created_at desc, <id> desc)` partial: `user_id is not null` | my mandates / my orders, keyset paging |
| `chat_sessions_user` | `chat_sessions (user_id, updated_at desc, session_id desc)` partial | my conversations |
| `profiles_created`, `profiles_email` | `(created_at desc, user_id desc)`, `(lower(email))` | operator user list and search |
| `<table>_user` | `(user_id, created_at desc, id desc)` on addresses, payment_methods, notifications, watchlist, disputes, data_requests; `(user_id, updated_at desc, id desc)` on support_tickets | per-user lists, keyset paging (`?cursor=`) |
| `notifications_unread` | `notifications (user_id, created_at desc, id desc)` partial: `read_at is null` | unread list and badge |
| `disputes_status`, `support_tickets_status` | `(status, <time> desc, id desc)` | operator queues |
| `merchant_reviews_visible` | `merchant_reviews (merchant_id, created_at desc, id desc)` partial: `not hidden` | public shop page |
| `ticket_messages_ticket`, `disputes_order`, `notifications_order`, `support_tickets_order` | FK columns | thread order, FK lookups |

## Rules the database enforces

| Rule | How | Migration step |
| --- | --- | --- |
| `data` is a JSON object | `jsonb_typeof(data) = 'object'` CHECK on `mandates` and `orders` | 10 |
| JSONB copy equals the lookup columns | `mandates_data_matches` (`mandate_id`, `status`), `orders_data_matches` (`order_id`, `mandate_id`, `state`, `pay_id`) | 10 |
| Only the 3 mandate statuses and 12 known order states | `mandates.status` and `orders.state` CHECK | 10 |
| One TBC payment per `pay_id` (callback idempotency) | `orders.pay_id` UNIQUE | 10 |
| No orphan orders or photos | FKs with `on delete restrict` | 10 |
| Photo rows carry a hash | `photos.sha256` CHECK `length(sha256) > 0` | 10 |
| Hashes are SHA-256 hex | `prev_hash`, `hash` CHECK `~ '^[0-9a-f]{64}$'`; `hash` UNIQUE | 20 |
| Audit is append-only | triggers `audit_no_update` (UPDATE, DELETE) and `audit_no_truncate` (TRUNCATE), function `audit_log_append_only()` | 20 |
| Audit rows chain (`prev_hash` = newest `hash`, 64 zeros when empty) | trigger `audit_chain_link`, function `audit_log_chain_link()` | 25 |
| Only allowed state transitions (`state.TRANSITIONS`) | trigger `orders_transition` -> `daraji_admin.check_order_transition()` + table `daraji_admin.order_transitions` (a test keeps it equal to Python) | 30 |
| P10: one active payment per mandate | partial unique index `orders_one_active_payment` (`PAYMENT_CREATED`, `HELD`, `INSPECTING`, `HUMAN_REVIEW`) | 30 |
| One open checkout per mandate (AP2) | partial unique index `orders_one_open_checkout` (`CHECKOUT_READY`, `APPROVAL_PENDING`) | 30 |
| `total > 0`, `confirmed_amount <= total` | `orders_amounts_valid` CHECK on `data` | 30 |
| No access for the public API roles | RLS on for every app table (no policies), all rights on tables, sequences, functions and the schema revoked from `anon`, `authenticated`; same for `daraji_admin` | 40 |
| Audit entries are written only through `audit_append()` (lock, link to newest hash, insert in one call) | function per schema; Python re-verifies every hash | 50 |
| No DB function can be hijacked through `search_path` | every DARAJI function pins `search_path = pg_catalog, pg_temp` | 60 |
| Chat snapshots are private, one per session | `chat_sessions` PK `session_id`, `data` object CHECK, RLS on, revoked from `anon`, `authenticated` | 80 |
| Preferences: allowlisted keys, typed values, private | `user_preferences` key CHECK, `value` type CHECK, RLS on, revoked from `anon`, `authenticated` | 100 |
| `orders.spend_at` equals the JSONB (`payment_created_at`, else `created_at`) | trigger `orders_spend_at` -> `daraji_admin.set_order_spend_at()` (pinned `search_path`) on every insert/update | 130 |
| User tables are private | RLS on for `profiles` and every step 150-200 table, all rights revoked from `anon`, `authenticated` | 140-200 |
| Roles and enums are closed lists | CHECK on `profiles.role` (`user`, `operator`), `locale`, notification `kind`/`channel`, dispute `reason`/`status`, ticket `category`/`status`/`priority`, consent `kind`, data request `kind`/`status` | 140-200 |
| A new order belongs to its mandate's owner | trigger `orders_inherit_owner` (before insert, pinned `search_path`) | 140 |
| One default address and one default card per user | partial unique indexes `addresses_one_default`, `payment_methods_one_default` (`where is_default`) | 150 |
| No full card number is ever stored | `payment_methods.last4 ~ '^[0-9]{4}$'`, `brand` letters only, `token_ref !~ '([0-9][ -]?){12,18}[0-9]'` (13-19 digits) | 150 |
| Notification links stay in the app | `notifications.link ~ '^/[^/]'` (no absolute or protocol-relative URL) | 160 |
| One watchlist row per product | unique `(user_id, merchant_id, product_id)` | 170 |
| One open dispute per order | partial unique index `disputes_one_open` (`open`, `under_review`); `resolved_at` set iff resolved/rejected | 180 |
| A ticket has a contact | `support_tickets_contact`: `user_id` or `email` | 180 |
| One review per order, rating 1-5 | `merchant_reviews.order_id` UNIQUE + FK, `rating` CHECK | 190 |
| One pending deletion request per user | partial unique index `data_requests_one_pending_delete`; `done_at` set iff not pending | 200 |
| Audit head checkpoints are append-only and private | triggers `audit_checkpoints_no_update` (UPDATE, DELETE) and `audit_checkpoints_no_truncate`, function `audit_checkpoints_append_only()` (pinned `search_path`), RLS on, revoked from `anon`, `authenticated` | 120 |

The backend connects as `postgres`, which bypasses RLS. The browser never talks to Supabase; it calls `/api` only.

## Performance

Speed on hosted Supabase is set by network round trips (30-80 ms each), not by query time (every app query
averages under 1 ms locally). Measured through a 20 ms RTT proxy (`backend/scripts/latency_proxy.py`):

| Operation | Before | After | How |
| --- | --- | --- | --- |
| Audit entry | 6.1 round trips | 1.2 | one SQL call `audit_append()` |
| State change + audit entry | 9.5 | 1.2 | `DB.transaction()` pipelines plain BEGIN/COMMIT; appends inside it do not wait |
| Audit poll (`GET /api/audit`) | 3.7 | 1.2 | `AuditLog.poll()`: incremental verify + entries in one pipeline |
| Whole T1 purchase at 50 ms RTT | 2.79 s (56 RT) | 2.25 s (45 RT) | the above + photo rows, state change and audit in one transaction |

The remaining round trips in a purchase are separate, durable audit writes around external calls (TBC, merchants,
LLM). They stay separate on purpose: wrapping a whole operation in one transaction would hold the audit lock
during HTTP calls and roll back audit evidence when TBC fails. Benchmark: `BENCH=1 uv run pytest
tests/test_bench_flow.py -s` and `uv run python -m scripts.db_bench --rtt-ms 50`.

### Query indexes (step 130)

Measured on a throwaway schema with 20k orders (real `Order` JSON, ~4.1 KB each), 100k audit rows and 50k
llm_calls, local Postgres, a loaded laptop (numbers are noisy; the orders of magnitude are not):

| Path | Before | After | How |
| --- | --- | --- | --- |
| Checkout replay guard (every purchase) | 9.1 s: loaded and parsed all 20k orders | 2.1 ms | `DB.checkout_in_use`, index `orders_checkout_key` |
| V1 spend window (every purchase and approval) | 8.9 s: loaded all orders in spend states | 9 ms | `DB.recent_spend`: SQL sums over `orders_spend_at` |
| Trust scan (every product research) | 12-20 ms, 20k-row seq window filtered | 0.8 ms | `audit_log_action_seq` |
| `GET /api/audit/head` (UI poll) | 7.7 ms p50 (50 ES256 verifies) | 2.1 ms | verified checkpoint signatures cached per row and key |

Not added: `llm_calls (created_at)`: 24 h usage went from ~4-10 ms to ~2-3.5 ms at 50k rows, inside run-to-run
noise, and `/api/llm/usage` was 4 ms p50 without it. `GET /api/orders` returns every order with its history
(~3.7 KB each): ~50 ms at 100 orders, 10-14 s and 75 MB at 20k; the frontend schema needs the full `OrderView`, so
paging or a lighter list is a frontend + API change. The first `/api/health` after start verifies the whole chain
once (~1 s at 100k rows); later polls check only new rows.

Regression tests: `backend/tests/test_db_roundtrips.py`; index usage with teeth: `test_db_query_plans.py`,
`test_query_indexes.py` (also: same answers as the old Python scans, audit reconnect, reconnect backoff).
All database test cases: [docs/plans/database/TEST-CASES.md](plans/database/TEST-CASES.md).

## Design decisions

- **Models as JSONB, lookups as columns.** `Order` has ~30 nested fields that changed during the hackathon; storing
  the pydantic model as JSONB means no migration per field. Columns exist only for what queries filter on (`state`,
  `pay_id`, `mandate_id`), and checks keep them equal to the JSONB.
- **Audit `ts` and `detail` are text.** The SHA-256 chain is computed over these exact strings; a
  `timestamptz`/`jsonb` round trip could change the bytes and break verification.
- **Hash computed in Python, chain checked in both places.** Python computes it under `pg_advisory_xact_lock`;
  Postgres refuses rows whose `prev_hash` does not link. A state change and its audit entry commit in one
  transaction.
- **Schema per demo reset.** Reset never deletes audit history; the new chain's first row records the old schema,
  its entry count and its last hash.
- **Photos.** By default files on the backend disk (`PHOTO_DIR`). With `PHOTO_STORE=cloudinary` they are uploaded to
  Cloudinary as private assets (`type=authenticated`, folder `CLOUDINARY_FOLDER`) and read back only through signed
  URLs built by the backend; the API secret stays in the backend. Either way `photos` holds the sha256 and the path
  (`cloudinary:<public_id>.<format>` for Cloudinary). There is no Supabase Storage bucket.
- **Catalogs and price history** are mock JSON files, not tables (backend README: real vs mock).
