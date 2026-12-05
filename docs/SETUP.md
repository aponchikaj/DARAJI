# Setup: from zero to a running DARAJI

This guide takes a fresh macOS or Linux machine to a running stack: Postgres (Supabase), the backend (orchestrator,
3 merchant MCP servers, TBC emulator) and the React frontend. Everything runs locally without any paid key: the
LLM can be switched to `mock`, and payments go to the local TBC emulator.

Short version, once the prerequisites are installed:

```bash
git clone https://github.com/aponchikaj/DARAJI.git && cd DARAJI
make setup                                        # uv sync + npm ci
cp backend/.env.example backend/.env.local
cp frontend/.env.example frontend/.env.local      # then put the local anon key in it (section 3)
make db-start                                     # local Supabase in Docker, migrations applied
make dev                                          # backend :8000 (+8101-8103, 8200) and frontend :5173
```

Open http://localhost:5173. API docs: http://localhost:8000/docs.

## 1. Prerequisites

| Tool | Version | Why | Install |
| --- | --- | --- | --- |
| Git | any | clone | system package |
| Python | 3.11 (`backend/.python-version`; `requires-python >= 3.11`) | backend | uv installs it for you |
| uv | 0.12 or newer (developed on 0.12.23) | Python deps, runs the backend | `brew install uv` or `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Node.js | 22.12 or newer (Vite 8 and Vitest 5 need `^22.12`; CI uses 22) | frontend | `brew install node@22`, nvm, or nodejs.org |
| npm | 10 (ships with Node 22) | frontend deps | with Node |
| Docker | Docker Desktop, OrbStack or Docker Engine, running | local Supabase | docker.com |
| Supabase CLI | 2.121.0 (pinned in CI) or newer 2.x | local Postgres + Auth, migrations | `brew install supabase/tap/supabase`; Linux: the `.deb`/`.rpm` from github.com/supabase/cli/releases |
| make | any (POSIX make) | one-command tasks | Xcode Command Line Tools / `build-essential` |

Check:

```bash
uv --version && node --version && npm --version && docker info --format '{{.ServerVersion}}' && supabase --version
```

## 2. Database: local Supabase

From the repo root (Docker must be running):

```bash
supabase start          # or: make db-start. First run pulls images (a few minutes).
supabase status         # prints URLs and local keys
```

`supabase start` applies every file in `supabase/migrations/` and then `supabase/seed.sql` (intentionally
empty). The backend creates its tables at startup by calling `daraji_admin.install_schema()`; you never run DDL
by hand. Local services:

| Service | URL |
| --- | --- |
| API (Auth, used by the browser for sign-in only) | http://127.0.0.1:54321 |
| Postgres | `postgresql://postgres:postgres@127.0.0.1:54322/postgres` |
| Studio (tables, SQL editor) | http://127.0.0.1:54323 |
| Mailpit (local auth emails) | http://127.0.0.1:54324 |

Other database commands:

```bash
supabase db reset       # or: make db-reset. WIPES local data, re-applies migrations + seed
supabase migration new <name>   # new SQL file in supabase/migrations/ (schema changes only this way)
supabase stop           # or: make db-stop
```

Schema, tables and rules: [DATABASE.md](DATABASE.md).

## 3. Environment files

Both apps read `.env.local` (gitignored). Copy the examples; the defaults already point at the local stack.

```bash
cp backend/.env.example backend/.env.local
cp frontend/.env.example frontend/.env.local
```

Never commit `.env.local`, and never put a real value in a `.env.example` (the repo is public).

### backend/.env.local

The example file explains every variable in place; this is the map. Empty value = default from
`backend/src/daraji_backend/config.py`.

| Section | Variables | Local value | Notes |
| --- | --- | --- | --- |
| 1. Database | `DATABASE_URL` | `postgresql://postgres:postgres@127.0.0.1:54322/postgres` (default) | Cloud: section 5 |
| | `DB_SCHEMA` | `daraji` | Demo reset creates `daraji_r<time>` |
| | `SUPABASE_URL` | `http://127.0.0.1:54321` | The backend verifies sign-in tokens against `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`; no secret needed |
| | `SUPABASE_JWT_AUDIENCE`, `SUPABASE_JWT_ISSUER`, `SUPABASE_JWKS_CACHE_SECONDS` | defaults | Issuer empty = `{SUPABASE_URL}/auth/v1` |
| | `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | empty | Not read by the backend; leave empty |
| 2. LLM | `LLM_PROVIDER` | `gemini`, or `mock` to run with no key | `mock` turns the Shopper chat off; the buy/inspect flow still works with demo photo markers |
| | `LLM_API_KEY` | your Gemini key | See "Getting keys" |
| | `LLM_FALLBACK_PROVIDER`, `GROQ_API_KEY` | `groq` + your Groq key, or empty | Backup only when Gemini is down |
| | `LLM_MODEL`, `LLM_VISION_MODEL`, `GROQ_*_MODEL`, tuning (`LLM_TEMPERATURE`, `LLM_CHAT_THINKING`, `LLM_CALL_TIMEOUT_S`, `LLM_BREAKER_*`, `LLM_BOTH_DOWN_RETRY_S`) | defaults | `LLM_FORCE_FALLBACK`, `LLM_FAULT_INJECT` are demo switches |
| 3. Agent | `AGENT_MAX_STEPS`, `AGENT_PREPARE_CHECKOUT`, `AGENT_PLAN_COMMIT`, `KB_ENABLED`, `SESSION_BUDGET_USD`, `INJECTION_CLASSIFIER`, `SEARCH_MODE`, `EMBEDDING_*`, `SEARCH_EMBED_TIMEOUT_S` | defaults | `SEARCH_MODE=hybrid` needs Gemini embeddings |
| 4. Payments | `PAYMENT_MODE` | `emulator` | `sandbox` = TBC sandbox (see "Getting keys") |
| | `TBC_BASE_URL` | `http://localhost:8200` | The emulator started by `run.sh` |
| | `TBC_API_KEY`, `TBC_CLIENT_ID`, `TBC_CLIENT_SECRET` | empty | Sandbox only |
| | `TBC_EXPIRATION_MINUTES`, `TBC_POLL_INTERVAL_SECONDS` | `12`, `5` | |
| | `PUBLIC_BASE_URL`, `FRONTEND_URL` | `http://localhost:8000`, `http://localhost:5173` | Sandbox callbacks need a public https URL (cloudflared or ngrok) |
| 5. Money rules | `PAYMENTS_ENABLED`, `MAX_SPEND_PER_HOUR`, `MAX_SPEND_PER_DAY`, `AUTO_APPROVE_LIMIT`, `AUTO_REFUND_LIMIT`, `INTENT_PRICE_TOLERANCE_PCT`, `HOLD_MAX_DAYS`, `AUTO_CAPTURE_HOURS`, `PARTIAL_CAPTURE_DISCOUNT_PERCENT`, `INSPECTOR_*`, `LLM_VISION_FALLBACK` | defaults | Policy and settlement limits |
| 6. Photos | `PHOTO_STORE` | `local` (`backend/data/photos`) | `cloudinary` + `CLOUDINARY_*` for private cloud storage |
| 7. Server | `APP_ENV`, `API_PORT`, `CORS_ORIGINS` | defaults | |
| | `ADMIN_TOKEN` | empty (admin/demo routes open) | Set a long random string when the demo is reachable from outside your laptop: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` |
| | `DEMO_RESET_ENABLED`, `CHAT_RATE_*`, `CONTACT_RATE_PER_IP`, `SESSION_TTL_HOURS`, `SESSION_RETENTION_DAYS` | defaults | |
| 8. Merchants | `MERCHANT_A/B/C_MCP_URL`, `MCP_SCHEMA_PIN` | defaults (`http://localhost:8101/mcp` ...) | Started by `backend/run.sh` |
| 9. Audit | `AUDIT_CHECKPOINT_EVERY_S`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` | defaults | OTel off when the endpoint is empty |

Check the configuration without printing secrets (run in `backend/`):

```bash
uv run python -m scripts.check_db          # connection, Postgres version, migrations present (password masked)
uv run python -m scripts.check_llm         # tool calling + vision with your LLM key
uv run python -m scripts.check_cloudinary  # only with PHOTO_STORE=cloudinary
uv run python -m scripts.check_tbc --auto  # payment round trip on the emulator
```

### frontend/.env.local

Vite exposes only `VITE_*` variables to the browser, so nothing here may be secret.

| Variable | Local value | Notes |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `/api` | The dev server proxies `/api` to `http://localhost:8000` |
| `VITE_SUPABASE_URL` | `http://127.0.0.1:54321` | Supabase Auth only (sign up, sign in, password reset) |
| `VITE_SUPABASE_ANON_KEY` | the **anon** or **publishable** key from `supabase status` | Public key. Never the service role or secret key |
| `VITE_DEFAULT_LOCALE` | `ka` | `ka` (Georgian) or `en` |

Without `VITE_SUPABASE_ANON_KEY` the anonymous demo still works; only sign-in and the account pages need it.

### Getting keys (only what you need)

| Key | Where | Needed for |
| --- | --- | --- |
| Gemini `LLM_API_KEY` | https://aistudio.google.com/apikey -> Create API key (starts with `AIza`) | The Shopper chat and vision Inspector. Free tier works with the default `gemini-3.5-flash-lite` |
| Groq `GROQ_API_KEY` | https://console.groq.com/keys -> Create API Key (starts with `gsk_`) | Optional backup LLM |
| Supabase local keys | `supabase status` | Frontend anon/publishable key |
| Supabase cloud | Project -> Connect (pooler URL); Project Settings -> API Keys (publishable key) | Section 5 |
| Cloudinary | https://console.cloudinary.com -> Settings -> API Keys | Optional photo storage |
| TBC sandbox | TBC developer portal / hackathon mentors: API key, client id, client secret, sandbox base URL | Optional; the emulator needs nothing. Never use production keys or real cards |

## 4. Running the stack

### Everything at once

```bash
make dev
```

`scripts/dev.sh` checks that ports 8000, 8101-8103, 8200 and 5173 are free, then starts `backend/run.sh` and the
Vite dev server. Ctrl+C stops all of them. Supabase is not started by `make dev`; start it once with
`make db-start`.

### Or one by one

```bash
# backend: TBC emulator :8200, merchants :8101 :8102 :8103, orchestrator :8000 (Ctrl+C stops all five)
cd backend && uv sync && ./run.sh

# frontend (second terminal)
cd frontend && npm ci && npm run dev
```

`run.sh` uses `backend/.venv/bin/python` (override with `PY=...`). For auto-reload on the orchestrator only:
`uv run fastapi dev src/daraji_backend/main.py --port 8000` (then start the emulator and merchants yourself,
see `run.sh`).

Health check:

```bash
curl localhost:8000/api/health        # direct
curl localhost:5173/api/health        # through the Vite proxy
```

`"payment_mode": "emulator"` and `"ok": true` mean the stack is up.

### Becoming an operator

Sign up at http://localhost:5173/signup, then promote yourself in Studio (SQL editor):

```sql
update daraji.profiles set role = 'operator' where email = 'you@example.com';
```

Operator pages (`/admin/users`, `/admin/disputes`, `/admin/tickets`) and `/api/admin/*` then work for that
account. Auth details: [API.md](API.md#auth).

## 5. Cloud Supabase instead of Docker

1. Create a project at https://supabase.com (region close to you; note the database password).
2. Apply the migrations from your machine. Use the **session pooler** URL (Project -> Connect -> Session pooler,
   port 5432); percent-encode special characters in the password:

   ```bash
   supabase db push --db-url "postgresql://postgres.<project-ref>:<db-password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require"
   ```

   Add `--dry-run` first to list what would be applied.
3. In `backend/.env.local`: `DATABASE_URL=<the same pooler URL with ?sslmode=require>` and
   `SUPABASE_URL=https://<project-ref>.supabase.co`. Remote URLs without TLS are refused. Do not use the
   transaction pooler (port 6543): the app keeps one session-level connection.
4. In `frontend/.env.local`: `VITE_SUPABASE_URL=https://<project-ref>.supabase.co` and the project's
   publishable (or anon) key.
5. In Authentication -> URL Configuration, set the Site URL to `http://localhost:5173` (or your deployed
   frontend) and add it to the redirect URLs, so confirmation and password-reset links come back to the app.

The tests never run against a remote database (they create and drop schemas); see section 6.

## 6. Tests, lint, build

```bash
make test     # backend pytest -m "not llm" + frontend vitest (live tests excluded)
make lint     # ruff check, ruff format --check, oxlint
make build    # frontend type-check + bundle
make check    # all three: what CI runs (.github/workflows/ci.yml)
```

- Backend DB tests use `TEST_DATABASE_URL`, default `postgresql://postgres:postgres@127.0.0.1:54322/postgres`
  (local Supabase). They refuse a non-local URL unless `ALLOW_REMOTE_TEST_DB=1` (throwaway databases only), and
  are skipped when Postgres is not reachable. They never read `backend/.env*`.
- Live LLM tests are marked `llm` and need keys: `cd backend && uv run pytest -m llm` (see `.github/workflows/evals.yml`).
- Frontend live contract test against a running backend:
  `cd frontend && LIVE_API=1 VITE_API_BASE_URL=http://localhost:8000/api npx vitest run src/api/live.test.ts`.
- Regenerate the API reference after changing routes: `make api-docs` (backend must be running).

## 7. Troubleshooting

**A port is busy** (`make dev` says "Ports already in use", or `address already in use`).
Find the process and stop it:

```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN     # also 8101 8102 8103 8200 5173
kill <pid>
```

Usually it is an earlier `run.sh` or `npm run dev` still running. For Supabase ports 54321-54324, another
Supabase project may be running: `supabase stop --all` stops every local Supabase instance, or `docker ps` to find it, or change the
ports in `supabase/config.toml` (and the URLs in both `.env.local` files).

**`Cannot connect to the Docker daemon`** or `supabase start` hangs. Start Docker Desktop / OrbStack (Linux:
`sudo systemctl start docker`, and add your user to the `docker` group). Check with `docker info`. If containers
are half-started: `supabase stop` then `supabase start`.

**Cloud database: `could not translate host name` or `Network is unreachable` on `db.<ref>.supabase.co`.**
The direct database host is IPv6-only and many home and CI networks have no IPv6. Use the session pooler URL
(`aws-0-<region>.pooler.supabase.com:5432`, user `postgres.<project-ref>`) as shown in section 5.

**Sign-up works but sign-in says "Email not confirmed"** (cloud). Cloud projects require email confirmation
by default. Click the link in the email, or for development disable it in Authentication -> Providers -> Email ->
"Confirm email", or confirm the user in Authentication -> Users. Locally confirmation is off
(`supabase/config.toml`: `enable_confirmations = false`); any auth email the local stack sends is in Mailpit at
http://127.0.0.1:54324. The confirmation link goes to the Site URL, so it must point at the frontend.

**Signed in, but `/api/me` returns 401.** The backend accepts only ES256 tokens and checks the issuer.
Make sure `SUPABASE_URL` in `backend/.env.local` is the same project the frontend signs in to, and that
`curl <SUPABASE_URL>/auth/v1/.well-known/jwks.json` lists an `ES256` key (local Supabase does; an older cloud
project may still use the legacy HS256 secret: enable asymmetric JWT signing keys in Project Settings -> JWT Keys).

**Backend stops with "Database migrations are missing"** or tests stop with "Local DB has no DARAJI migrations". The database has no
migrations: run `supabase db reset` (local) or `supabase db push --db-url ...` (cloud).

**`TEST_DATABASE_URL is not local`.** Tests only run against localhost. Unset `TEST_DATABASE_URL` or point it at
local Supabase.

**The chat answers nothing / LLM errors.** Check `LLM_API_KEY` with `uv run python -m scripts.check_llm`, or set
`LLM_PROVIDER=mock` to demo the payment flow without a model. `GET /api/health` shows the LLM status.

**`npm ci` fails with an engine error.** Use Node 22.12 or newer (`node --version`).
