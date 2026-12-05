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

## Branches

- `main`: stable, demo-ready
- `lazare`: frontend work
