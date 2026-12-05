# Contributing to DARAJI

Setup first: [docs/SETUP.md](docs/SETUP.md). API reference: [docs/API.md](docs/API.md). Project rules for
humans and coding agents: [CLAUDE.md](CLAUDE.md).

## Branches

| Branch | Purpose |
| --- | --- |
| `main` | Stable and demo-ready. It must always run. Changes arrive by PR/merge only. |
| `lazare` | Frontend work (`frontend/`) |
| `nika` | Backend work (`backend/`) |

Work on your own branch (or a short-lived branch off it), make small commits, and open a PR into `main`.
Pull `main` into your branch often so the merge stays small.

## Folder ownership

| Who | Role | Owns |
| --- | --- | --- |
| Jaba Jabjubinski | CTO | architecture, reviews, `contracts.py` sign-off |
| Nika | Backend | `backend/`, `supabase/migrations/` |
| Lazare | Frontend | `frontend/` |

Stay in your own folder. A change that crosses the boundary (API shape, contracts, a new endpoint the frontend
needs) needs both owners' agreement before it is merged.

**`backend/src/daraji_backend/contracts.py` is frozen.** It holds every cross-component type. Changing it needs
both Nika and Jaba; the frontend Zod schemas (`frontend/src/api/schemas.ts`) follow in the same PR or right after.

## Commits

Commits are currently unsigned:

```bash
git -c commit.gpgsign=false commit -m "fix(policy): reject expired checkout JWT"
```

Code, docs and commit messages are in English. Use a short imperative subject (`feat:`, `fix:`, `docs:`,
`test:`, `chore:` prefixes with an optional scope are the convention in the history).

## Before you open a PR

Run what CI runs (`.github/workflows/ci.yml`):

```bash
make check        # make lint + make test + make build
```

That is `ruff check` + `ruff format --check` + `pytest -m "not llm"` for the backend (needs local Supabase:
`make db-start`), and `oxlint` + `vitest` + `tsc -b && vite build` for the frontend. Also:

- New environment variable: add it to the matching `.env.example` (`backend/` or `frontend/`) in the same
  commit, with a comment saying where the value comes from. Never a real value.
- Schema change: a new SQL file from `supabase migration new <name>` that adds steps to
  `daraji_admin.schema_steps`. No ad-hoc DDL in app code. Check with `supabase db reset`.
- Route added or changed: regenerate the API reference with `make api-docs` (backend running) and commit
  `docs/API.md`.
- UI text: add the key to both `frontend/src/i18n/ka.ts` and `en.ts` (a test enforces the same keys).
- Agent or policy change: the eval gate (`.github/workflows/evals.yml`) runs on PRs that touch
  `agent/`, `policy/` or `tests/evals/`.

## Never break

- The LLM never moves money. Only the deterministic Policy engine calls the payment adapter; the agent's only
  purchase tool is `request_purchase(checkout_id)`.
- Merchant free text stays quarantined until the injection filter passes it.
- The audit log is append-only (no update or delete paths).

## Secrets

The repository is public. Never commit:

- `.env`, `.env.local` or any file with a real key, token, password or database URL with a password;
- `backend/keys/` (AP2 signing keys), `backend/data/` (photos);
- `node_modules/`, `dist/`, `.venv/`, `supabase/.temp/`.

`.gitignore` covers these, but check `git status` and `git diff --staged` before every commit. No real money,
real cards or production TBC keys: the emulator or the TBC sandbox only. If a secret was pushed, rotate it at
the provider right away (removing the commit is not enough) and tell the team.
