# DARAJI backend

Python 3.11, FastAPI, uv, PostgreSQL on Supabase. The AI agent buys on a sale, holds the money on TBC (`preAuth`)
and pays the merchant only after the delivered item passes a photo check.

## Setup and run

```bash
cd backend
uv sync
cp .env.example .env.local        # fill DATABASE_URL, LLM_API_KEY (never commit .env.local)
./run.sh                          # TBC emulator :8200, merchants :8101/:8102, orchestrator :8000
```

Only the API: `uv run fastapi dev src/daraji_backend/main.py --port 8000`. Health: `curl localhost:8000/api/health`.
API docs: http://localhost:8000/docs. The frontend calls `/api` through the Vite proxy.

### Database

PostgreSQL 17 on Supabase (hosted for the demo, `supabase start` locally). Details and diagram: [docs/DATABASE.md](../docs/DATABASE.md).

- Schema comes only from `supabase/migrations/`. The backend calls `daraji_admin.install_schema('<DB_SCHEMA>')` at startup and never runs DDL itself.
- App data lives in the private schema `daraji` (not exposed by the Supabase API); RLS is on for every table and the API roles `anon`/`authenticated` have no rights. The browser never talks to Supabase.
- The audit log is append-only (triggers) and SHA-256 hash-chained; Postgres also refuses a row whose `prev_hash` does not link. `GET /api/audit` checks new rows on each poll (`?after_seq=<last seq>` returns only new entries); `?full=true` re-hashes the whole chain. A state change and its audit entry commit together.
- Order rules are enforced twice: in Python, and in Postgres (allowed state transitions, one active payment per mandate, one open checkout per mandate, amounts).
- Connection: local `supabase start` (default `DATABASE_URL`), or the hosted direct connection or session pooler (port 5432) with `?sslmode=require`. The transaction pooler (6543) is refused at startup because the per-connection `search_path` would not stick.
- Setup: `supabase start && supabase db reset` (repo root), then `uv run python -m scripts.check_db` (connection) and `uv run python -m scripts.db_bench` (latency).
- Photos: on the backend disk by default, or private Cloudinary assets with `PHOTO_STORE=cloudinary` (signed URLs only; check with `uv run python -m scripts.check_cloudinary`).
- Known limits: one shared synchronous connection, reopened if it drops, with a `statement_timeout` (enough for a single-user demo).
- Demo day: [docs/plans/database/demo-day-checklist.md](../docs/plans/database/demo-day-checklist.md).

LLM: Gemini by default (`LLM_PROVIDER=gemini`, `LLM_API_KEY` = Google AI Studio key, model `gemini-3.5-flash-lite`).
The free tier allows only 5 requests/min on `gemini-3.5-flash`; one agent turn makes 5-8 calls, so use flash-lite
or enable billing on the Google project and set `LLM_MODEL=gemini-3.5-flash`. 429s are retried after Google's
`retryDelay`. `LLM_PROVIDER=anthropic` switches to Claude (`claude-opus-5`). Without a key, `LLM_PROVIDER=mock`:
the Shopper is off (use `POST /api/purchase`) and the Inspector reads a marker from the photos in `demo_assets/`.

## Checks

| Command | What it checks | Needs |
| --- | --- | --- |
| `uv run pytest` | 171 tests: T1-T12, P1-P10, settlement, audit chain, DB, settings, injection filter, frontend API | Postgres (`TEST_DATABASE_URL`) |
| `./smoke.sh` | the whole chain on real processes, no LLM; own schema, dropped at the end | Postgres |
| `uv run ruff check . && uv run ruff format --check .` | lint and format | - |
| `uv run python -m scripts.check_tbc --auto` | TBC checklist against the emulator | `./run.sh` |
| `uv run python -m scripts.check_tbc` | same checklist on the sandbox, prints approval_url to pay with the test card | sandbox keys in `.env.local` |
| `uv run python -m scripts.check_llm` | tool calling, vision verdict, injection classifier on the real model (passes on gemini-3.5-flash-lite) | `LLM_API_KEY` |

Without Postgres the DB-dependent tests are skipped (`s`); the rest still run.

## Layout

```
src/daraji_backend/
  main.py             FastAPI app (`app`)
  contracts.py        all shared pydantic models
  config.py           settings (.env, .env.local)
  orchestrator/       app.py (routes), service.py (flows, timers), state.py, db.py, pg.py, merchant_client.py
  agent/              shopper.py (tool loop), inspector.py (vision verdict), llm.py (provider layer)
  policy/             rules.py (P1-P10, pure), gateway.py (only caller of payments), injection.py, settlement.py
  payments/tbc.py     TBC Checkout adapter
  emulator/app.py     local TBC emulator
  merchants/          core.py (logic), server.py (MCP), data/*.json
  ap2/                mandates.py, bundle.py (verify_bundle), keys.py
  audit/log.py        append-only audit log with SHA-256 chain
tests/                pytest (scenarios/ = T1-T12)
scripts/              check_tbc.py, check_llm.py
```

## How the AI is used

The LLM never touches money. The Shopper turns the Georgian request into a mandate, searches, compares and calls
`request_purchase(checkout_id)`. The Inspector describes photos as strict JSON. Every money decision is made by the
Policy engine (plain code in `policy/`), and only `policy/gateway.py` calls the TBC adapter.

## Real vs mock

| Component | Status | Notes |
| --- | --- | --- |
| LLM tool calling, Georgian dialogue | real | Gemini (or Claude), `agent/shopper.py` |
| MCP protocol | real | streamable HTTP, two servers |
| Policy engine, audit log | real | P1-P10; SHA-256 chain in Postgres, append-only trigger |
| Vision inspection | real | Gemini vision (or Claude), `agent/inspector.py` |
| Database | real | Postgres / Supabase: migrations, RLS, append-only hash-chained audit log, DB-level order rules |
| Delivery photos | real | backend disk by default; private Cloudinary assets with `PHOTO_STORE=cloudinary` |
| TBC Checkout | sandbox or emulator | one adapter, `TBC_BASE_URL` selects |
| AP2 mandates | imitation | JWT ES256, no SD-JWT or Credential Provider |
| Merchants, catalogs, delivery | mock | JSON files, delivery status set by a demo button |
| Price history, cashback terms | mock | static JSON |
| User auth | none | one demo user |

## Error scenarios

| Scenario | Behaviour | Test |
| --- | --- | --- |
| Reservation fails (fake stock) | the agent tries the other merchant with the same mandate | T3 |
| Injection in merchant text | P8 -> DENY, merchant blocked for the session | T4 |
| Inflated discount | P6 -> NEEDS_APPROVAL, the real % is shown | `test_fake_discount_needs_approval` |
| Card declined / payment expired | PAYMENT_FAILED with resultCode, reservation released | T5, `test_expired_payment_via_poll` |
| Callback never arrives | polling every `TBC_POLL_INTERVAL_SECONDS` | `test_expired_payment_via_poll` |
| Callback arrives twice | state changes once, both callbacks logged | T10 |
| completion/cancel returns 4xx/5xx | state kept, audit entry + warning in the human console | `test_tbc_error_keeps_state_and_warns` |
| Inspector returns invalid JSON | one retry, then HUMAN_REVIEW | `test_invalid_verdict_twice_goes_to_human` |
| Same photo on another order / repeat complaint | fraud signal -> HUMAN_REVIEW | T9, `test_complaints.py` |
| No LLM key | `/api/chat` returns a clear error, the server keeps running | `test_llm_errors.py` |
| Server restart | orders and audit stay in the database; a demo reset stays in effect | `test_data_survives_restart`, `test_8_*` |
| TBC unreachable (connect error, timeout) | `TbcError(0)`; after a capture/cancel the status is re-read, so a call that went through is not lost; the background loop keeps going | `test_5_*` |
| Payment never reaches a final status | after `TBC_EXPIRATION_MINUTES` + 1 the order fails once, the reservation is released | `test_6_*` |
| Complaint while the 24 h timer is due | timers re-check the state under the lock, the complaint wins | `test_1_*` |
| Low-confidence "no damage" verdict | ask for more photos, then a human; never a full capture on a guess | `test_2_*` |

## Trade-offs and scaling

- The Policy engine is code, not an LLM: deterministic and testable, but every new scenario needs a new rule.
- preAuth instead of escrow: an existing bank mechanism; holds are capped at 7 days (Visa remote auth).
- Audit appends are serialized with `pg_advisory_xact_lock`: safe across processes, but writes are sequential.
  At scale: a separate audit service or Merkle batches.
- The orchestrator is one process (asyncio lock). For several instances: optimistic locking by order version and a
  callback queue keyed by `payId`.
- `LLM_TEMPERATURE` is used by Gemini for the Inspector and the classifier (determinism for the verdict); the agent
  loop keeps the model default. Claude ignores it (`claude-opus-5` rejects sampling parameters).

## Open items

- CLAUDE.md asks for a psycopg pool; the backend uses one shared connection that reconnects (D09).
- Cloudinary photo storage (`PHOTO_STORE=cloudinary`) is built and unit-tested; the live check
  (`scripts.check_cloudinary`) still needs the team's Cloudinary keys (D06).

## API (port 8000)

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/api/health` | status, payment mode, audit chain check |
| POST | `/api/chat` `{session_id, message}` | Shopper. Returns `reply`, `events`, `steps` |
| GET | `/api/chat/{session_id}/steps?since=N` | live agent steps (`label_ka`, `status`: running/done/error, `busy`); poll once a second while POST /api/chat runs |
| GET | `/api/products/compare?query=&max_price=` | both merchants: price, `claimed_discount_pct`, `real_discount_pct`, `discount_honest`; no LLM |
| POST | `/api/mandates` | create a mandate without the agent (fallback) |
| POST | `/api/mandates/{id}/confirm` `{terms?}` | the user signs the mandate |
| GET | `/api/mandates/{id}` | mandate |
| POST | `/api/purchase` `{mandate_id, merchant_id, product_id}` | buy without the LLM (demo fallback) |
| GET | `/api/orders`, `/api/orders/{id}` | orders: `state`, `decision`, `approval_url`, `tbc_status`, `pending_offer`, `warning`, `history` |
| POST | `/api/orders/{id}/approve`, `/deny` | approve or deny a purchase over the limit |
| POST | `/api/orders/{id}/refresh` | re-read the TBC status now |
| POST | `/api/orders/{id}/confirm-ok` | "all good" -> full capture |
| POST | `/api/orders/{id}/photos` multipart `files[]`, `complaint` | photo -> Inspector -> Policy; returns `verdict`, `action` |
| POST | `/api/orders/{id}/offer` `{accept}` | accept or decline the discount for a minor defect |
| POST | `/api/orders/{id}/human` `{action, amount?}` | human console: `capture_full`, `capture_partial`, `release` |
| GET | `/api/orders/{id}/bundle` | evidence bundle + `verify_bundle` result |
| GET | `/api/audit?order_id=&after_seq=&full=` | audit log + `chain_ok`; `after_seq` for polling, `full=true` re-checks every row |
| POST | `/api/demo/reset` | restart the demo: active holds are released first, then a new schema (kept across restarts via `data/active_schema`) and merchant stock restored; old orders and audit kept, the new chain records the old last hash. Off with `DEMO_RESET_ENABLED=false` |
| POST | `/api/demo/orders/{id}/deliver` `{damaged}` | demo button: delivered |
| POST | `/api/demo/orders/{id}/fast-forward` `{timer}` | `auto_capture` (24 h) or `hold_expiry` (7 days) |
| POST | `/payments/tbc/callback` | TBC callback; status is re-read with GET |
| GET | `/ui/return?order=` | back from the TBC page: re-reads the status, redirects to `FRONTEND_URL/?order=...` |

`/api/chat` events: `mandate_draft`, `comparison` (same fields as `/api/products/compare`), `out_of_stock`,
`decision` (`order_id`, `outcome`, `failed_rules`, `reasons_ka`, `approval_url`), `loop_limit`.
User-facing text (`reasons_ka`, `label_ka`, agent replies) is Georgian; render it with the `mtavruli()` helper.
