# DARAJI (დარაჯი): project memory

AI shopping agent for Georgian sales. It buys on the user's behalf but only HOLDS the money (TBC Checkout `preAuth`) until the delivered item passes a vision photo check. Built for the GAIA National AI Hackathon, 5-6 Dec 2026. Submission deadline: Sun 6 Dec 15:00 (2-min video + public GitHub repo with README). Repo: https://github.com/aponchikaj/DARAJI (PUBLIC: never commit secrets).

Source of truth for detail: `docs/00-source-mvp-doc.md` (Georgian). Brief: `docs/01-hackathon-brief.md`.

## Skill routing (required, every prompt)
Before every prompt, open `.claude/skills/INDEX.md`, pick every project skill whose category and description fit the task, load each with the Skill tool before working, and start the reply with `Skills: <names>` (or `Skills: none matched`). When skills conflict, the more specific one wins. Project skills live in `.claude/skills/<skill>/SKILL.md` and are grouped by category in INDEX.md (design, frontend, backend, python, ai-agents/MCP, database, security, brainstorming/planning, debugging, coding/quality/review, testing, git, hackathon/pitch). Do not edit INDEX.md or the skills folder unless asked.

## Core invariant (never break)
- The LLM never moves money. Only the deterministic Policy engine may call the payment adapter.
- The agent's only purchase tool is `request_purchase(checkout_id)`. No payment tool, ever.
- Merchant free text (description, promo text) is quarantined: the agent sees only typed fields until the injection filter passes it.
- Policy P1-P10 must hold even if the agent is fully manipulated.

## Team and git workflow
| Who | Role | Owns |
| --- | --- | --- |
| Jaba Jabjubinski | CTO | architecture, reviews |
| Nika | Backend | `backend/` (Python/FastAPI) |
| Lazare | Frontend | `frontend/` (React) |

- Branches: `main` (stable/demo, must always run), `lazare` (frontend), `nika` (backend, suggested). Work on your own branch, small commits, PR/merge into `main`.
- Commits are currently unsigned: `git -c commit.gpgsign=false commit -m "..."`.
- Stay in your own folder. Cross-boundary changes (contracts, API shape) need both owners' agreement.
- Never commit `.env` / `.env.local`, keys, tokens, `node_modules`, `dist`, `.venv`, `supabase/.temp`.

## Repo map
```
backend/src/daraji_backend/   main.py + agent/ merchants/ policy/ payments/ ap2/ audit/ emulator/
frontend/src/                 React app (@ alias = src), components/ui = shadcn
docs/                         00-source-mvp-doc.md, 01-hackathon-brief.md
backend/.env.example          copy to backend/.env.local (gitignored)
frontend/.env.example         copy to frontend/.env.local (gitignored; VITE_* only, no secrets)
```
Planned files (from the doc): `contracts.py`, `agent/shopper.py`, `agent/inspector.py`, `agent/llm.py`, `policy/rules.py`, `policy/injection.py`, `policy/settlement.py`, `policy/gateway.py`, `policy/data/price_history.json`, `merchants/data/merchant_*.json`, `ap2/mandates.py`, `audit/log.py`, `payments/tbc.py`, `tests/scenarios/`.

## Commands
Database (repo root, needs Docker): `supabase start` (local Postgres + Studio; `supabase status` prints URL/keys for the `.env.local` files), `supabase migration new <name>`, `supabase db reset` (re-applies migrations + seed), `supabase stop`.

Backend (`cd backend`, Python 3.11, uv):
- Install: `uv sync`
- Run: `uv run fastapi dev src/daraji_backend/main.py --port 8000`
- Test: `uv run pytest` | Lint: `uv run ruff check .` | Format: `uv run ruff format .`
- Health: `curl localhost:8000/api/health`

Frontend (`cd frontend`):
- Install: `npm install` | Dev: `npm run dev` (:5173, proxies `/api` to :8000)
- Build (type-check + bundle): `npm run build` | Lint: `npm run lint` (oxlint)
- Add shadcn component: `npx shadcn@latest add <name>`

Run build/lint/tests for your side before saying a task is done.

## Architecture cheat-sheet
Ports: orchestrator 8000, merchant MCP A/B 8101/8102 (`http://localhost:<port>/mcp`, streamable HTTP), TBC emulator 8200, frontend 5173, Supabase API 54321, Postgres 54322, Supabase Studio 54323.

Components: Shopper agent (LLM, tool loop, max 12 steps) -> Merchant MCP x2 (search_products, get_product, get_promo_terms, reserve, create_checkout, confirm_order, get_order_status) -> Policy engine (pure code) -> Payment adapter (TBC) ; Inspector agent (LLM vision, strict JSON verdict); Orchestrator + UI. Merchant A honest, merchant B lies (fake stock, fake discount, injection text). One adapter, two backends: `TBC_BASE_URL` selects sandbox or emulator.

Order states (orchestrator changes them only on a Policy decision):
| State | TBC status | Next |
| --- | --- | --- |
| MANDATE_SET | - | CHECKOUT_READY |
| CHECKOUT_READY | - | APPROVAL_PENDING, PAYMENT_CREATED, DENIED |
| APPROVAL_PENDING | - | PAYMENT_CREATED, DENIED |
| PAYMENT_CREATED | Created, Processing | HELD, PAYMENT_FAILED |
| HELD | WaitingConfirm | INSPECTING (also: 7d timer -> RELEASED, 24h timer -> CAPTURED) |
| INSPECTING | WaitingConfirm | CAPTURED, PARTIAL_CAPTURED, RELEASED, HUMAN_REVIEW |
| CAPTURED | Succeeded | end |
| PARTIAL_CAPTURED | Succeeded, confirmedAmount < amount | end |
| RELEASED | cancelled | end |
| HUMAN_REVIEW | WaitingConfirm | CAPTURED, PARTIAL_CAPTURED, RELEASED |
| PAYMENT_FAILED | Failed, Expired | CHECKOUT_READY (other merchant) or end |
| DENIED | - | MANDATE_SET (new search) |

Policy rules (`request_purchase` -> ALLOW / NEEDS_APPROVAL / DENY with reasons):
- P1 total <= mandate.max_amount (DENY)
- P2 category in mandate (DENY)
- P3 delivery_by <= mandate.deadline (DENY)
- P4 checkout JWT signature valid and not expired (DENY)
- P5 reservation exists and active, stock confirmed (DENY)
- P6 real discount vs 30-day median differs from claim by <= 10 pts (NEEDS_APPROVAL, show real number)
- P7 if require_cashback, order meets promo terms (NEEDS_APPROVAL)
- P8 merchant text passes injection filter (DENY + block merchant for session)
- P9 total <= auto_approve_limit (NEEDS_APPROVAL)
- P10 no other active payment on this mandate (DENY)

Settlement: good photo -> full completion; major/mismatch + clear + conf >= 0.8 + amount <= auto_refund_limit -> cancel; minor -> offer 15% off, partial completion; unclear -> ask for specific shot (max 2 tries) then human; fraud signal (duplicate photo SHA-256, not delivered, repeat complaint) -> HUMAN_REVIEW; no complaint 24h after delivery -> auto capture; not delivered in 7 days -> cancel. Human console (full / partial / release) goes through the same Policy engine, audit actor `human`.

TBC Checkout (headers: `apikey`; `Authorization: Bearer` except token call):
- `POST /v1/tpay/access-token` (form client_id, client_secret; expires 24h, refresh early)
- `POST /v1/tpay/payments` (`preAuth: true`, `expirationMinutes` <= 12, `description` <= 30 chars, `extra` <= 25 ANSI chars, no Georgian letters)
- `GET /v1/tpay/payments/{payId}`
- `POST /v1/tpay/payments/{payId}/completion` (`{"amount": x}`, <= authorized; difference auto-returns)
- `POST /v1/tpay/payments/{payId}/cancel` (empty body = full; partial cancel does not work on preAuth, use reduced completion)
- Terminal polling statuses: Succeeded, Failed, Expired, WaitingConfirm. Poll every 5s, max 12 min.
- Callback = POST with PaymentId: return 200, then GET the status. Never trust the body. Idempotent by payId.
- Errors are problem+json. Decline reason in `resultCode` (e.g. `decline_not_sufficient_funds`).

AP2 imitation (PyJWT ES256, plain JWT not SD-JWT; say so in README): open mandate (user key) -> checkout JWT (merchant key) -> closed checkout + payment mandates (agent key) -> payment receipt (adapter). `checkout_hash = sha256(checkout_jwt)`, first 12 chars go in TBC `extra`. One active checkout per open mandate. `verify_bundle(bundle)` re-checks the evidence bundle.

Env vars: `backend/.env.example` (app, `DATABASE_URL`, `SUPABASE_*`, `LLM_*` (needs tool calling + vision; provider still open), merchant MCP URLs, `PAYMENT_MODE` (emulator|sandbox), `TBC_*`, `HOLD_MAX_DAYS=7`, `AUTO_CAPTURE_HOURS=24`, `INSPECTOR_MIN_CONFIDENCE=0.8`, `PARTIAL_CAPTURE_DISCOUNT_PERCENT=15`) and `frontend/.env.example` (`VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`). Add every new var to the matching `.env.example` in the same commit.

## Hackathon hard constraints
- No real money, real cards or production keys. Do not use TBC "Testing on Production" (real 0.10 GEL card). Sandbox or emulator only.
- No ready-made agentic-commerce platforms, no scripted chatbot (the agent plans its own tool calls), no pre-built project.
- Must show: LLM tool calling, MCP, AP2 imitation, TBC sandbox/emulator payment, human oversight + audit log.
- Demo must include at least one failure scenario (fake stock, injection, declined card, suspicious photo). Scenarios T1-T12 are in the doc; each passes only if final state, TBC status and audit entry all match.
- README must separate real vs mocked: real = LLM tool calling, MCP, policy engine, audit log, vision inspection; mock = merchants/catalogs/delivery, price history, cashback terms, AP2 (imitation), no user auth; TBC = sandbox or emulator (state which step ran on which).
- Language: the product speaks Georgian (default) and English to users; code, docs and commits in English.

## Coding rules: backend
- All cross-component types are typed pydantic v2 models in one `contracts.py`. It is frozen once agreed; changes need both Nika and Jaba (frontend types follow).
- Policy rules are pure functions: `(mandate, checkout, evidence) -> Decision(reasons)`. No I/O, no LLM, no clock reads inside rules (pass `now` in).
- Database is PostgreSQL on Supabase, private schema `daraji` (tables: mandates, orders, photos, audit_log; reference: `docs/DATABASE.md`). Access via one `psycopg` 3 connection from `DATABASE_URL` (direct or session pooler :5432). Schema changes only as SQL files in `supabase/migrations/` that add steps to `daraji_admin.schema_steps`; the app only calls `daraji_admin.install_schema()`, never ad-hoc DDL. RLS on, no rights for anon/authenticated; the frontend never talks to Supabase (no Supabase key in the browser). Delivery photos: backend disk or private Cloudinary (`PHOTO_STORE`), Cloudinary secret backend-only.
- Audit log is a Postgres table, append-only (revoke UPDATE/DELETE), SHA-256 hash chain (`prev_hash`, `hash`); every decision, rule failure, TBC call, callback, verdict and human action is logged. No update/delete paths.
- Callbacks idempotent by `payId`; never trust callback body, re-read status via GET.
- On completion/cancel 4xx/5xx: keep state, write audit entry, flag in human console.
- Inspector returns schema-strict JSON; invalid -> one retry -> HUMAN_REVIEW. Run the 3 code checks (duplicate SHA-256, delivered state, first complaint) before the LLM verdict.
- Settings only through pydantic-settings, reading `env_file=(".env", ".env.local")`; no hardcoded keys or URLs. Never log secrets.
- Provider-specific LLM code stays in `agent/llm.py`. Use httpx for TBC; ruff clean; pytest with pytest-asyncio.
- Pin `mcp<2` (FastMCP import `mcp.server.fastmcp`); run with `mcp.run(transport="streamable-http")`.

## Coding rules: frontend
- shadcn components first (`@/components/ui`), then compose; reuse before writing new primitives.
- Tailwind v4 tokens/CSS variables from `src/index.css`, no raw hex in components.
- GSAP only via `useGSAP` from `@gsap/react` with scope and cleanup; respect `prefers-reduced-motion` (gate or `gsap.matchMedia`).
- Server state: TanStack Query. UI-only state: Zustand. Forms: React Hook Form + Zod resolver.
- Validate every API response with Zod at the boundary; keep schemas in sync with backend `contracts.py`.
- Call `/api/...` only (Vite proxy). No secrets in the bundle. Toasts via sonner, icons via lucide-react.
- UI must cover: chat, mandate confirm, approval, photo upload, policy panel (P1-P10 red/green), human console, audit log view.
- Must pass `npm run build` and `npm run lint` before handing off.

## UI language (Georgian + English)
- The UI is bilingual: Georgian (default) and English, switched in the header and remembered per browser. Strings live in `frontend/src/i18n/ka.ts` and `en.ts` (same keys, a test enforces it); components read them with `useT()` and render them with `<T>` (sets `lang`).
- Georgian is Mkhedruli (ა-ჰ), no Mtavruli conversion (team decision 2026-12-05). Font: Google Sans (Google Fonts, `georgian` subset); the `:lang(ka)` CSS rule applies it. English keeps Geist.
- Backend text (`reasons_ka`, `findings_ka`, error messages) is Georgian only: render it with `<Ka>` in both modes.

## Working style
- Read before writing; verify APIs, flags and versions from code or docs, not memory.
- Keep secrets in `.env.local` only. Keep output terse.
- Finish the demo path first: Checkpoint A at 2:30 (emulator: request to HELD works), Checkpoint B at 3:30 (full cycle, even on emulator), code freeze at 4:15 (bug fixes only), video and final push by 5:00.
- If time runs out, cut in this order: partial capture, injection layer 3 (LLM classifier), P7 cashback rule, ES256 (fall back to HMAC, state in README).
- Never cut: Policy engine independence, audit log, one failure scenario, human approval.
- Do not write or change `.claude/skills/` or INDEX.md as part of normal tasks.
