# AI work: execution order

Written 2026-12-05. Source of truth for each task: `docs/research/ai-agent/tasks.json` (status) and `tasks/<ID>-*.md` (plan). Order rule: demo-visible and safety-critical first, foundations before dependents, anything that needs a key, real photos or a Nika + Jaba decision waits in its own wave.

## Wave 1: demo safety and visible AI behaviour (now, no key needed)

Contracts fixed first, then three parallel slices with disjoint files.

| Slice | Tasks | Files owned | Depends |
| --- | --- | --- | --- |
| A backend: agent | AI-87 no-silent-switch guard, AI-64 error contract (backend) | `agent/shopper.py`, `tests/test_research_guard.py`, `tests/test_agent_context.py` | AI-80 (done) |
| B backend: API | AI-63 chat input validation, AI-69 LLM status (backend), AI-71 inspection API, AI-85 trust from the audit | `orchestrator/app.py`, `orchestrator/research.py`, `orchestrator/service.py`, `agent/llm.py` (status only), tests | AI-04, AI-57, AI-79 (done) |
| C frontend | AI-64 UI, AI-69 header chip, AI-71 verdict badge, AI-73 Zod sync, AI-83 research on the comparison table | `frontend/src/**` | contracts below |
| Lead | AI-88 docs and demo script, AI-79 polish tests, integration | `README.md`, `docs/`, `backend/tests/test_product_research.py` | all slices |

### Contracts (agreed before the slices start)

- Chat error reply: `{reply, events: [], error: true, error_kind: "unavailable"|"refused"|"truncated"|"invalid"|"auth", retryable: bool}`. Busy: `{..., error: true, busy: true, retryable: true}`.
- `GET /api/health` adds `llm_status: {primary, backup|null, breaker_open, last_provider|null, fallbacks}`, or `null` in mock mode.
- `GET /api/orders/{order_id}/inspection` returns `{order_id, verdict|null, samples|null, agreement|null, degraded, provider|null, model|null, prompt_sha|null, at|null}`; 404 for an unknown order.
- `POST /api/chat`: `message` 1..2000 characters after strip, `session_id` matches `^[A-Za-z0-9_-]{1,64}$`; otherwise 422.
- `GET /api/products/research` is unchanged; merchants that faked stock (audit `reserve_failed` OUT_OF_STOCK) now count as untrusted.
- Agent guard: reserving the research `best` product when the user picked another and has not agreed returns `{ok: false, error, hint}` and audits `switch_needs_consent`.

### Checkpoint 1

- [x] `cd backend && uv run ruff check . && uv run pytest -q` green (667 passed, 0 failed)
- [x] `cd frontend && npm run build && npm run lint && npx vitest run` green (160 passed)
- [ ] Demo path by hand on the emulator: pick B's X200, see the research card, accept, policy path to HELD
- [x] Commit per slice, push `lazare`

## Wave 2: robustness and operator controls (after Checkpoint 1)

Done 2026-12-06: AI-65, AI-66, AI-67, AI-74, AI-42 (P12), AI-84, AI-86 (shop C), AI-19, AI-22. AI-20 persist sessions, AI-68 chat history API, AI-44 verify-evidence button also done. Checkpoint 2: backend 693 passed, frontend 165 passed, smoke.sh 17/17 on real processes.

AI-65 admin token, AI-66 chat rate limit, AI-67 session TTL, AI-20 persist sessions, then AI-68 chat history API, AI-74 API docs, AI-44 verify-evidence button, AI-42 intent-match rule (contract-free variant), AI-84 research eval cases, AI-86 third local merchant, AI-19 thinking level, AI-22 compaction.

Checkpoint 2: same commands; restart the backend mid-chat and the conversation survives (AI-20).

## Wave 3: needs a key, real photos or a decision

| Task | Blocked on |
| --- | --- |
| Live evals and red-team (`-m llm`), AI-51, AI-53 CI gate | `LLM_API_KEY` / `GROQ_API_KEY` in `backend/.env.local`; CI secrets |
| AI-08 Groq vision rehearsal, AI-23 Georgian quality eval, AI-78 classifier measurement | keys |
| AI-56 reference images, AI-58 labeled photo set | real photos taken by the team (no faces, EXIF stripped) |
| AI-38 category Literal, AI-60 text-in-image (contract variant) | Nika + Jaba (`contracts.py` frozen) |
| AI-21 prepare_checkout | deferred: eval cases and scripted tests use reserve + create_checkout |

## Wave 4: after the hackathon

RAG (AI-32..36), AI-24 SSE stream, AI-25 preference memory, AI-43 plan-commit step, AI-47 MCP schema pinning, AI-48 audit head anchoring, AI-55 OpenTelemetry, AI-59 pHash, AI-61 EXIF, AI-62 second-opinion vision.

## Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| All of this is in `backend/` (Nika's folder) | Merge conflicts, surprise for the backend owner | Small commits per slice on `lazare`; review with Nika before merging to `main` |
| Nothing has run against a real LLM yet | Prompt or tool changes may misbehave live | Wave 3 live evals first thing once keys are in `.env.local` |
| Groq free tier (8K TPM) | Backup throttled mid-demo | 6K token budget on the backup; rehearse with `check_llm --force-fallback` |

## Status 2026-12-06

Waves 1, 2 and 4 are built and pushed: 81 of 88 tasks done. Backend 928 passed, 0 failed; frontend 187 passed; smoke.sh 17/17 on real processes. All new behaviour is off by default or additive (SEARCH_MODE=lexical, AGENT_PREPARE_CHECKOUT=false, AGENT_PLAN_COMMIT=false, MCP_SCHEMA_PIN=warn, OTel off, INSPECTOR_SECOND_MODEL empty).

Partial (code done, the run needs something only the team can provide): AI-08, AI-23, AI-32, AI-78 need API keys; AI-56, AI-58 need real photos; AI-38 needs Nika + Jaba (contracts.py).
