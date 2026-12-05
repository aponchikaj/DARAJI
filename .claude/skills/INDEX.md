# DARAJI Project Skills Index

Before every prompt, scan this index and load every skill that fits with the Skill tool.
When skills conflict, the more specific one wins; add none that do not fit.
Skills live flat in `.claude/skills/<name>/SKILL.md`; categories exist only here.

## Task to skills

| Task | Load from |
|---|---|
| New UI screen or component | design + ui-components-and-styling + motion + frontend |
| UX flow, copy, accessibility | ux + design (review) |
| New FastAPI endpoint | backend + python + testing |
| Table, query or migration (Postgres/Supabase) | database + backend |
| Payment hold / TBC preAuth flow | backend + security + testing (payment-testing) |
| Agent, MCP tool, policy engine, injection filter | ai-agents-and-mcp + security + python |
| Bug or failing test | debugging + testing |
| Idea, scope or plan | brainstorming-and-planning |
| Before commit or merge | coding-and-quality + git |
| Before submit (README, demo, pitch) | hackathon-and-pitch + coding-and-quality |

## Design (visual UI, taste, review)

| skill | when to use |
|---|---|
| `impeccable` | Shape, build and audit polished UI; main design workflow. |
| `frontend-design` | Distinctive, production-grade frontend interfaces avoiding generic AI look. |
| `refactoring-ui` | Practical visual hierarchy, spacing, color fixes for existing screens. |
| `anti-ui-slop` | Strip generic AI-looking UI patterns before shipping. |
| `design-review` | Review a built UI against design quality criteria. |
| `web-design-guidelines` | Check UI code against web interface guidelines. |

## UX (flows, heuristics, accessibility)

| skill | when to use |
|---|---|
| `ux-heuristics` | Evaluate flows with usability heuristics (checkout, approval, dispute). |
| `ux-master` | UX decisions: flows, IA, copy, interaction patterns. |
| `onboarding-planner` | Design first-run and onboarding flow for the agent. |
| `accessibility-audit` | Quick WCAG accessibility audit of pages and components. |

## Frontend (React, TypeScript, Vite, state)

| skill | when to use |
|---|---|
| `ecc-react-patterns` | React 19 component, hooks and composition patterns. |
| `react-best-practices` | React performance and correctness rules. |
| `react-state-management` | Zustand/TanStack Query state placement and patterns. |
| `ecc-vite-patterns` | Vite config, env, build and dev-server patterns. |
| `typescript-advanced-types` | Generics, utility types, Zod-inferred types, strict typing. |

## UI components and styling

| skill | when to use |
|---|---|
| `tailwind-design-system` | Tailwind v4 tokens, theme and component system. |
| `ui-component-libraries` | Pick shadcn, Magic UI or other component building blocks. |
| `ui-typography` | Type scale, pairing and readable text styling. |
| `design-system` | Define and apply tokens, components and consistent patterns. |

## Motion (GSAP, microinteractions)

| skill | when to use |
|---|---|
| `gsap-core` | GSAP tweens, easing and core API. |
| `gsap-react` | useGSAP, cleanup and GSAP in React 19. |
| `gsap-timeline` | Sequence animations with timelines and labels. |
| `gsap-scrolltrigger` | Scroll-driven animation and pinning. |
| `gsap-performance` | Keep GSAP animations at 60fps. |
| `microinteractions` | Small feedback animations for buttons, states, hold/verify moments. |

## Backend (FastAPI, API design)

| skill | when to use |
|---|---|
| `ecc-fastapi-patterns` | FastAPI routers, dependencies, pydantic v2, lifespan, async. |
| `backend-api-design` | REST endpoint structure, status codes, versioning. |
| `api-design-principles` | Resource modeling, pagination, error contracts. |
| `auth-implementation-patterns` | JWT, sessions, token signing and verification flows. |
| `error-handling-patterns` | Consistent error types, retries, and failure responses. |

## Python (3.11, uv, pytest, ruff)

| skill | when to use |
|---|---|
| `ecc-python-patterns` | Idiomatic Python, typing, dataclasses and project structure. |
| `python-best-practices` | Python style, packaging and tooling conventions. |
| `ecc-python-testing` | pytest fixtures, parametrization, mocking, coverage. |
| `python-testing-strategies` | What and how to test in Python services. |

## Database (PostgreSQL, Supabase)

| skill | when to use |
|---|---|
| `postgresql-table-design` | Postgres schema, types, constraints, indexes for new tables. |
| `ecc-postgres-patterns` | Queries, indexing, connection pooling, Supabase-friendly Postgres patterns. |
| `ecc-database-migrations` | Writing safe, reversible SQL migrations in supabase/migrations. |

## AI agents and MCP

| skill | when to use |
|---|---|
| `build-mcp-server` | Design and build an MCP server (FastMCP) with good tools. |
| `ecc-mcp-server-patterns` | MCP server structure, transports, resources and tools. |
| `tool-design` | Write LLM tool schemas and descriptions agents use well. |
| `ecc-agent-security-hardening` | Prompt injection, tool abuse and policy-engine hardening for agents. |
| `context-fundamentals` | Manage agent context window, prompts and memory. |
| `ecc-agent-eval` | Evaluate agent behavior, tool calls and vision-check outcomes. |

## Security (defensive)

| skill | when to use |
|---|---|
| `security-best-practices` | Secure-by-default review for Python and TypeScript code. |
| `ecc-security-review` | Checklist review of auth, input, secrets and payment code. |
| `js-security-audit` | Audit React/TypeScript frontend for XSS and token leaks. |
| `security-threat-model` | Threat model the agent, payment hold and audit log. |
| `env-secrets-manager` | Keep API keys, JWT keys and TBC credentials out of the repo. |

## Brainstorming and planning

| skill | when to use |
|---|---|
| `brainstorming` | Explore intent and options before building a feature. |
| `deep-brainstorming` | Multi-angle ideation for hard product or demo decisions. |
| `writing-plans` | Turn a spec into a step-by-step implementation plan. |
| `idea-validation` | Pressure-test an idea before committing hackathon time. |
| `addy-spec-driven-development` | Write the spec first, then implement against it. |

## Debugging

| skill | when to use |
|---|---|
| `systematic-debugging` | Root-cause bugs methodically before proposing fixes. |
| `debugging-strategies` | Techniques for tracing hard bugs and flaky behavior. |
| `diagnose` | Reproduce, minimise and diagnose failures step by step. |
| `find-bugs` | Scan changes for likely bugs before merge. |

## Coding and quality

| skill | when to use |
|---|---|
| `clean-code` | Naming, function size and readability rules. |
| `code-review` | Review code changes for correctness and quality. |
| `addy-code-simplification` | Simplify code without changing behavior. |
| `verification-before-completion` | Run checks and show evidence before saying done. |
| `requesting-code-review` | Prepare a change for review with context. |

## Testing

| skill | when to use |
|---|---|
| `tdd` | Red-green-refactor workflow for new logic (policy engine, filters). |
| `vitest` | Vitest unit and component tests for the React frontend. |
| `webapp-testing` | Drive and verify the web app in a real browser. |
| `api-testing` | Test HTTP APIs: auth, CRUD, errors, schema validation. |
| `payment-testing` | Test payment flows: preAuth, capture, void, webhooks, idempotency. |

## Git

| skill | when to use |
|---|---|
| `commit` | Write clean, conventional commit messages. |
| `ecc-git-workflow` | Branching, merging and PR workflow. |
| `pr-writer` | Write clear pull request descriptions. |

## Hackathon, docs and pitch

| skill | when to use |
|---|---|
| `submit-to-hackathon` | Prepare and complete the hackathon submission. |
| `create-pitch-deck` | Structure the pitch deck and demo-day story. |
| `technical-documentation` | Write README and technical docs clearly. |
| `ship-gate` | Pre-release audit: security, quality and deploy readiness checks. |
| `ecc-ui-demo` | Record the 2-minute UI demo video with Playwright. |
