# DARAJI (დარაჯი)

AI shopping agent for Georgian e-commerce sales: it buys on the user's behalf, but only **holds** the money (TBC Checkout `preAuth`) until the delivered item passes a photo check. Built at the GAIA National AI Hackathon 2026 (Agentic Payments and AI E-commerce), 5-6 Dec 2026.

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
backend/    FastAPI orchestrator (:8000) + agent, merchants (MCP :8101/:8102),
            policy, payments, ap2, audit, emulator (TBC emulator :8200)
frontend/   React UI (:5173), proxies /api to :8000
supabase/   Supabase CLI project: config.toml, migrations/, seed.sql
docs/       MVP technical doc and hackathon brief
```

## Run

```bash
cp backend/.env.example backend/.env.local
cp frontend/.env.example frontend/.env.local

# database (needs Docker): prints the local DB URL and keys for the .env.local files
supabase start

# backend
cd backend && uv sync && uv run fastapi dev src/daraji_backend/main.py --port 8000

# frontend
cd frontend && npm install && npm run dev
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

## Branches

- `main`: stable, demo-ready
- `lazare`: frontend work
