# DARAJI database plan (Supabase PostgreSQL)

Owner: Lazare. Branch: `lazare`. ClickUp: `DARAJI > Plans > Database (Lazare)` (tasks D01-D11).
Written 2026-12-05 from the code on `lazare` at `09562ac` (main + nika). Deadline: Sun 6 Dec 15:00, code freeze 4:15 before video.

One file per ClickUp task. Each file is a step-by-step implementation plan (tests first, exact files, exact commands).
Read this page first: it holds the analysis every task file relies on.

## 1. What exists today

| Piece | Where | State |
| --- | --- | --- |
| Connection | `backend/src/daraji_backend/orchestrator/pg.py` | One sync `psycopg` 3 connection, `autocommit=True`, `prepare_threshold=None`, `SET search_path` per schema. Refuses the Supabase transaction pooler (`:6543`). |
| Data access | `backend/src/daraji_backend/orchestrator/db.py` | Class `DB`: mandates, orders, photos, two sequences. Models stored as `JSONB` (`data`), lookup fields as columns (`state`, `pay_id`, `mandate_id`). One `threading.RLock` around the shared connection. |
| Audit log | `backend/src/daraji_backend/audit/log.py` | `audit_log` table, SHA-256 hash chain computed in Python, append serialized with `pg_advisory_xact_lock`, triggers block UPDATE / DELETE / TRUNCATE. `verify_chain()` re-reads every row. |
| Schema creation | `db.py` `SCHEMA`, `log.py` `SCHEMA` | `CREATE TABLE IF NOT EXISTS` run by the app at startup. No `supabase/migrations/` folder exists. |
| Demo reset | `orchestrator/service.py` `demo_reset()` | Creates a new schema `<DB_SCHEMA>_r<timestamp>` with empty tables, records the old chain's last hash. Nothing is deleted. Active schema name stored in a file next to `PHOTO_DIR`. |
| Photos | `service.py` `upload_photos()` | Bytes written to local disk (`PHOTO_DIR`), row in `photos` with path + sha256. `SUPABASE_STORAGE_BUCKET` setting exists but is unused. |
| Tests | `backend/tests/conftest.py`, `test_db_pg.py`, `test_audit_pg.py` + scenario tests | Each test gets its own random schema `t_<hex>`, dropped afterwards. 181 tests pass on local Supabase (`127.0.0.1:54322`). |
| Local DB | `supabase/config.toml` | Postgres 17, API exposes schemas `public`, `graphql_public`. Migrations and seed enabled, no files yet. |
| Hosted DB | none yet | `.env.local` points at local Supabase only. |

Tables today (all in one schema, default `public`):

```
mandates(mandate_id text PK, status text CHECK, data jsonb, updated_at timestamptz)
orders(order_id text PK, mandate_id text FK, state text CHECK(12 states), pay_id text UNIQUE, data jsonb, updated_at)
photos(photo_id bigserial PK, order_id text FK, sha256 text, path text, created_at TEXT)
audit_log(seq bigserial PK, ts TEXT, order_id, actor, action, detail TEXT, prev_hash, hash UNIQUE)
sequences: mandate_seq, order_seq (start 1001)
indexes: orders(mandate_id), orders(state), photos(sha256), audit_log(order_id)
```

## 2. Findings (ranked)

| # | Severity | Finding | Evidence | Fixed in |
| --- | --- | --- | --- | --- |
| F1 | **Critical** | Tables live in schema `public`, RLS is off, and Supabase grants `anon` and `authenticated` full rights on every new table in `public` (default privileges). `public` is exposed by the Supabase REST API. On a hosted project anyone with the anon key (it is public by design) can read and change orders and mandates, and INSERT forged audit rows. | `pg_default_acl`: `public|postgres|...anon=arwdDxtm...`; `config.toml [api] schemas = ["public", ...]`; no `ENABLE ROW LEVEL SECURITY` anywhere | D07 |
| F2 | High | Schema is created by app code at startup, not by migrations. Breaks the project rule "schema changes only as SQL files in `supabase/migrations/`" and leaves hosted and local free to drift. | `db.py` `SCHEMA`, `log.py` `SCHEMA` | D03 |
| F3 | High | A state change and its audit entry are two separate commits (`save_order` autocommits, then `audit.append`). A crash or DB error between them leaves a state change with no audit entry. | `service.py` `_move()` lines 100-104; same pattern at 266-267, 283-284, 385-386 | D04 |
| F4 | Medium | Order state rules (`state.TRANSITIONS`) and "one active payment per mandate" (P10) live only in Python. Nothing in the database stops a bad write. | `state.py`, `service.py` `ACTIVE_PAYMENT_STATES` | D05 |
| F5 | Medium | `GET /api/audit` re-hashes the whole chain on every call; the frontend polls every 2 s. Fine locally with a few hundred rows; on hosted Supabase it pulls the full table over the network each poll. | `app.py` `audit()` -> `verify_chain()` | D09 |
| F6 | Medium | One shared connection, no reconnect. A dropped connection (venue wifi, Supabase restart) breaks every request until the backend restarts. No `statement_timeout`. | `pg.py` `connect()`, `db.py` `DB.__init__` | D09 |
| F7 | Low | Types: `photos.created_at` is `TEXT` (should be `timestamptz`), `BIGSERIAL` instead of identity, FK `photos.order_id` has no index of its own, audit lookups by order sort by `seq` without a matching index. `audit_log.ts` and `detail` as `TEXT` are intentional (hash is computed over exact bytes) and stay. | `db.py`, `log.py` DDL | D03 |
| F8 | Low | JSONB copy and columns can disagree (`data->>'state'` vs `state`): nothing checks it. | `db.py` `save_order` | D03 |
| F9 | Low | Photos only on local disk; Storage bucket configured but unused. Works for a one-laptop demo. Decision: optional Cloudinary store instead of Supabase Storage (`PHOTO_STORE=cloudinary`, private `authenticated` assets, signed URLs). | `service.py` `upload_photos()` | D06 (optional, Cloudinary) |
| F10 | Info | Hosted Supabase direct connections (`db.<ref>.supabase.co:5432`) are IPv6 by default; venue wifi is often IPv4-only. The session pooler (`aws-0-<region>.pooler.supabase.com:5432`, user `postgres.<ref>`) works over IPv4 and keeps `search_path`. Check the exact string in the dashboard "Connect" dialog. | Supabase docs; `pg.py` already refuses `:6543` | D01 |

What is already good and must not regress: hash chain + advisory lock (concurrent writers keep one chain, tested), append-only triggers, transaction pooler refusal, per-test schemas, demo reset that never deletes audit data, `pay_id UNIQUE` (callback idempotency T10).

## 3. Target design

1. **Migrations own the schema.** `supabase/migrations/` creates a private admin schema `daraji_admin` with a tiny step registry:
   `daraji_admin.schema_steps(step_no, name, ddl)` holds DDL templates (`%1$I` = target schema);
   `daraji_admin.install_schema(target)` applies every step not yet applied to `target` and records it in `daraji_admin.installed_steps`;
   `daraji_admin.upgrade_all()` re-runs it for every installed schema. Every later migration = insert new steps + `select daraji_admin.upgrade_all();`.
   This keeps demo reset (new schema at runtime) and per-test schemas working with one source of truth.
2. **The app never runs DDL.** `DB` and `AuditLog` call `select daraji_admin.install_schema(%s)`; if migrations are missing they fail with a clear message.
3. **Private schema.** Default `DB_SCHEMA=daraji` (not in the REST API's schema list), RLS on for every table, all rights revoked from `anon` and `authenticated`. Backend uses the `postgres` role (bypasses RLS). The frontend never talks to Supabase (it calls `/api` only), so it needs no Supabase key.
4. **Database backstops for Python rules:** transition trigger mirrors `state.TRANSITIONS`, partial unique indexes for "one active payment" and "one open checkout" per mandate, JSONB/column consistency checks, audit `prev_hash` must link to the last entry.
5. **Atomic writes:** state change + audit entry in one transaction.
6. **Robust connection:** reconnect on a broken connection, `statement_timeout`, `application_name`; cheap audit verification for polling.

## 4. Task order and dependencies

```
D01 setup ──► D10 test guard ──► D03 migrations ──► D04 audit ──► D05 guards ──► D07 security ──► D08 reset ──► D09 perf ──► D11 docs
                                        │                                                                         ▲
                                        └──► D02 ERD (after D03, docs only) ──────────────────────────────────────┘
                                        └──► D06 storage (optional, last; cut first if late)
```

| Order | File | ClickUp | Est. | Priority | Touches Nika's `backend/`? |
| --- | --- | --- | --- | --- | --- |
| 1 | [D01-supabase-setup.md](D01-supabase-setup.md) | D01 | 30 min | urgent | no (env only) |
| 2 | [D10-test-database.md](D10-test-database.md) | D10 | 20 min | high | `tests/conftest.py` |
| 3 | [D03-migrations.md](D03-migrations.md) | D03 | 60 min | urgent | `pg.py`, `db.py`, `log.py`, tests |
| 4 | [D04-audit-log.md](D04-audit-log.md) | D04 | 45 min | urgent | `db.py`, `service.py` |
| 5 | [D05-db-safety.md](D05-db-safety.md) | D05 | 45 min | high | `tests/test_db_pg.py` fixtures |
| 6 | [D07-security.md](D07-security.md) | D07 | 40 min | urgent | `config.py`, `.env.example` |
| 7 | [D08-seed-demo-reset.md](D08-seed-demo-reset.md) | D08 | 30 min | normal | tests only |
| 8 | [D09-db-access-performance.md](D09-db-access-performance.md) | D09 | 60 min | high | `pg.py`, `db.py`, `log.py`, `app.py` |
| 9 | [D02-schema-erd.md](D02-schema-erd.md) | D02 | 20 min | normal | no (docs) |
| 10 | [D06-photo-storage.md](D06-photo-storage.md) | D06 | 60 min | low, optional; Cloudinary (not Supabase Storage), done locally, live check needs keys | `service.py`, new `photos.py` |
| 11 | [D11-demo-fallback-readme.md](D11-demo-fallback-readme.md) | D11 | 30 min | normal | `backend/README.md` DB section |

Progress is tracked in ClickUp (`DARAJI > Plans > Database (Lazare)`); the files here are the plans, not the status.

If time runs short, cut in this order: D06, D09 Task 3 (bench), D02 diagram polish. Never cut: D03, D04, D07.

## 5. Working rules for every task

- Work on branch `lazare`. Small commits, unsigned: `git -c commit.gpgsign=false commit -m "..."`.
- Changes inside `backend/` are Nika's folder: post the diff to Nika before merging (CLAUDE.md "cross-boundary changes need both owners' agreement"). Migrations in `supabase/` are yours.
- Never edit a migration file after it has run on the hosted project; add a new one.
- Inside a `schema_steps.ddl` template every literal `%` must be written `%%` (it goes through `format()`).
- Before saying a task is done, run from `backend/`:
  `uv run pytest -q` (all green), `uv run ruff check . && uv run ruff format --check .`
  and from repo root after migration changes: `supabase db reset` (re-applies all migrations to local).
- Never commit `.env*` except `.env.example`; never paste the DB password or service role key anywhere.

## 6. Commands

| What | Command (repo root unless noted) |
| --- | --- |
| Start / status local DB | `supabase start` / `supabase status` |
| New migration file | `supabase migration new <name>` |
| Re-apply all migrations locally (wipes local data) | `supabase db reset` |
| Push migrations to hosted | `supabase link --project-ref <ref>` then `supabase db push` |
| SQL shell (local) | `psql postgresql://postgres:postgres@127.0.0.1:54322/postgres` |
| Backend tests | `cd backend && uv run pytest -q` |
| One test file | `cd backend && uv run pytest tests/test_schema_install.py -v` |
