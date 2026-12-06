# DARAJI (დარაჯი)

**An AI agent that shops for you, and a guard that never lets it lose your money.**

DARAJI ("the guard") buys during Georgian online sales on the user's behalf. It never pays the shop up front: the
money is only **held** on the card (TBC Checkout `preAuth`) and goes to the shop after the delivered item passes
a photo check. Built at the GAIA National AI Hackathon 2026, track Agentic Payments and AI E-commerce (5-6 Dec 2026).

**The problem.** Sales are where shoppers get burned: fake "−50%" discounts, fake stock, pushy texts, and a damaged
or wrong item after the money is already gone. An AI agent that pays on its own makes this worse: one tricked
model, one lost payment.

**How it works**

1. **You set the rules.** In a Georgian chat the agent turns your request into a mandate (max amount, category,
   deadline, auto-approve limit) that you sign.
2. **The agent shops.** It searches three shops over MCP, compares prices, checks the real discount against
   30-day price history and reserves the best offer.
3. **Code, not the AI, decides about money.** Every purchase passes the Policy engine (rules P1-P12: limits,
   category, deadline, shop signature, stock, fake discount, cashback terms, prompt injection, one active
   payment). It allows, denies or asks you. The model has no payment tool at all.
4. **The money is only held.** TBC Checkout `preAuth` blocks the amount; nothing reaches the shop yet.
5. **The photo decides.** After delivery a vision Inspector checks the photos: OK -> capture, damaged -> refund
   or a discount offer, unsure -> more photos or a human. No complaint within 24 h of delivery ->
   capture; no delivery within 7 days -> the hold is released.
6. **Everything is provable.** Each step goes to an append-only, SHA-256 hash-chained audit log, with signed
   AP2-style mandates and receipts that anyone can verify.

**Demo video:** _link here_ · **Live check:** `make check` (1291 backend tests, lint, build)

## Quick start

Needs uv, Node.js 22.12+, Docker and the Supabase CLI. Full guide, every env variable and troubleshooting:
[docs/SETUP.md](docs/SETUP.md).

```bash
make setup                                        # uv sync + npm ci
cp backend/.env.example backend/.env.local        # defaults work locally; add LLM_API_KEY or set LLM_PROVIDER=mock
cp frontend/.env.example frontend/.env.local      # add the anon key from `supabase status` for sign-in
make db-start                                     # local Supabase (Docker), migrations applied
make dev                                          # API :8000 (+ merchants 8101-8103, TBC emulator 8200), UI :5173
```

Open http://localhost:5173 (API docs: http://localhost:8000/docs). `make check` runs lint, tests and build, the
same as CI.

| Doc | What |
| --- | --- |
| [docs/SETUP.md](docs/SETUP.md) | From-zero setup, env files, keys, cloud Supabase, troubleshooting |
| [docs/API.md](docs/API.md) | Every endpoint with its auth, error shapes, pagination (generated) |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Branches, ownership, checks before a PR, secrets |
| [docs/DATABASE.md](docs/DATABASE.md) | Schema, migrations, audit chain |
| [backend/README.md](backend/README.md) | Backend internals, checks, error scenarios |

## Features

**Buy with a guard on the money**
- Chat with the Shopper agent (Georgian or English); it proposes a spending rule (mandate) you sign, searches
  three shops over MCP, compares real vs claimed discounts and researches the same model at other shops.
- Every purchase goes through the Policy engine (P1-P10, spend limits, kill switch); a human approves what is
  over the auto-approve limit.
- The money is only held (TBC Checkout `preAuth`). After delivery a vision Inspector checks the photos: good ->
  capture, damaged or wrong -> release or a partial-capture offer, unclear or suspicious -> human review.
- Human console, live payment timeline, policy panel (red/green per rule) and a hash-chained audit log with AP2
  evidence bundles that can be verified link by link.

**User platform** (Supabase Auth sign-up and sign-in; anonymous demo use keeps working)
- Pages: dashboard (money held, spent this month), orders with timeline and dispute button, mandates,
  past conversations, watchlist with price alerts, notifications, disputes, support tickets.
- Account: profile and default limits, address book, saved cards (masked metadata only), notification settings,
  privacy (consents, data export, account deletion request).
- Public: shop directory with trust stats and reviews, pricing, buyer protection, help, contact, about, status.
- Operator (role `operator` in `profiles`): users and roles, dispute queue, support queue, review moderation.
  Money actions stay on the human console and go through the Policy engine.
- API: `/api/me/*` (Bearer token), `/api/admin/*` (operator), `/api/merchants`, `/api/contact`. See
  [docs/API.md](docs/API.md).

## Team

| Who | Role | Works in |
| --- | --- | --- |
| Jaba Jabjubinski | CTO | architecture, reviews |
| Nika | Backend | `backend/` (Python, FastAPI) |
| Lazare | Frontend | `frontend/` (React) |

## Stack

- **Backend:** Python 3.11, FastAPI, MCP Python SDK (`mcp<2`), pydantic v2, PyJWT (ES256), httpx. Managed with `uv`.
- **Database:** PostgreSQL on Supabase (local stack via Supabase CLI + Docker). Backend uses `psycopg` 3 for SQL; schema changes are SQL migrations in `supabase/migrations/`. Delivery photos on the backend disk, or private Cloudinary assets (`PHOTO_STORE=cloudinary`).
- **Frontend:** Vite, React 19, TypeScript, Tailwind CSS v4, shadcn/ui, GSAP (`@gsap/react`), React Router, TanStack Query, Zustand, Zod, React Hook Form, lucide-react, sonner. The browser calls only `/api` (no Supabase client).

## Layout

```
backend/    FastAPI orchestrator (:8000) + agent, merchants (MCP :8101-:8103),
            policy, payments, ap2, audit, emulator (TBC emulator :8200)
frontend/   React UI (:5173), proxies /api to :8000
supabase/   Supabase CLI project: config.toml, migrations/, seed.sql
docs/       MVP technical doc, hackathon brief, SETUP.md, API.md, DATABASE.md, plans
scripts/    dev.sh (whole stack), gen_api_docs.py (docs/API.md)
.github/    CI (lint, tests, build) and the agent eval gate
Makefile    setup, dev, test, lint, build, check, db-*, api-docs
```

## Run

Short version in [Quick start](#quick-start); step by step in [docs/SETUP.md](docs/SETUP.md). Without make:

```bash
supabase start                                    # needs Docker
cd backend && uv sync && ./run.sh                 # emulator 8200, merchants 8101-8103, API 8000
cd frontend && npm ci && npm run dev              # UI 5173, proxies /api to :8000
```

Health check: `curl localhost:8000/api/health` or `http://localhost:5173/api/health` through the Vite proxy.

## Database

PostgreSQL 17 on Supabase. The schema comes only from `supabase/migrations/`; app data lives in the private schema
`daraji` with RLS on, and the browser never talks to Supabase. The audit log is append-only and SHA-256 hash-chained,
and Postgres enforces the order rules (state transitions, one active payment per mandate, amounts).
Tables, diagram and rules: [docs/DATABASE.md](docs/DATABASE.md). Demo day: [docs/plans/database/demo-day-checklist.md](docs/plans/database/demo-day-checklist.md).

## AI: models, agent and safety

| Part | What | Real or mocked |
| --- | --- | --- |
| Shopper agent | LLM tool loop (max 12 steps), 8 tools: `propose_mandate`, `search_products`, `get_product`, `get_promo_terms`, `research_product`, `reserve`, `create_checkout`, `request_purchase`. Answers in Georgian or English (the language of the user's message). | Real (LLM tool calling) |
| Primary LLM | Gemini via `google-genai` (default `gemini-3.5-flash-lite`) | Real |
| Backup LLM | Groq: `openai/gpt-oss-120b` (chat), `openai/gpt-oss-20b` (injection classifier), `qwen/qwen3.8-27b` (vision, Groq preview model). Used only when Gemini is unavailable (429, 5xx, timeout), with a circuit breaker. The chat shows "backup model" when Groq answered. | Real |
| Inspector | Vision verdict as strict JSON; 3 samples, money is captured only when every sample says "match, no damage, clear" | Real (vision LLM) |
| Product research | When the user picks a product, deterministic code compares it with the same model or an equivalent at every other shop (trusted first, local Georgian shops first, then the cheapest after cashback, then the fastest delivery); the agent offers the better one and must ask before switching (`orchestrator/research.py`, `GET /api/products/research`) | Real code over mocked catalogs, merchant profiles and price history |
| Merchants | 2 MCP servers (FastMCP, streamable HTTP); merchant B lies (fake stock, inflated discount, injection text) | Mocked catalogs, real MCP |
| Policy engine | P1-P10 + V1 (spend per hour/day) + K1 (kill switch), pure code; the only path to the payment adapter | Real |
| Injection defence | Agent has no payment tool; every merchant string normalized (NFKC, zero-width, homoglyphs) and filtered; text that passes reaches the model inside per-session markers (spotlighting); optional LLM classifier | Real |
| AP2 | ES256 JWT imitation of intent, checkout and payment mandates; `human_present` mode, `jti` replay protection. Plain JWT, not SD-JWT VC: see `docs/research/ai-agent/ap2-conformance.md` | Imitation |
| Audit | Postgres, append-only, SHA-256 hash chain; every tool call carries provider, model and prompt hash | Real |

The LLM never moves money: a fully manipulated agent can only ask `request_purchase`, and the deterministic Policy engine decides. Research and the AI task plan: `docs/research/ai-agent/`, implementation plans: `docs/plans/ai/`.

## Real vs mocked (rest of the system)

| Part | Real or mocked |
| --- | --- |
| Payments | TBC Checkout through one adapter. `PAYMENT_MODE=emulator` (default): local TBC emulator on :8200 with the same API (preAuth, completion, cancel, callbacks). `PAYMENT_MODE=sandbox`: TBC sandbox. `GET /api/health` shows which one is active. No real money, cards or production keys. |
| Merchants, catalogs, stock, delivery | Mocked (JSON catalogs; delivery is marked by the demo controls) |
| Price history (30-day median for P6), cashback terms | Mocked data |
| User accounts | Real Supabase Auth; the backend verifies ES256 tokens itself. The anonymous demo flow needs no account |
| Database, audit log, Policy engine | Real (Postgres on Supabase) |

## Branches and contributing

- `main`: stable, demo-ready
- `lazare`: frontend work
- `nika`: backend work

Ownership, commit command, checks before a PR and secret handling: [CONTRIBUTING.md](CONTRIBUTING.md).
