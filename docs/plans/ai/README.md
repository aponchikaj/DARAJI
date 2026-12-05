# DARAJI AI plan

Owner: Lazare (AI work spans `backend/`, Nika's folder: coordinate before merging to `main`; `contracts.py` and `policy/settlement.py` changes need Nika + Jaba). Branch: `lazare`. Written 2026-12-05.

Research and the full task list (88 tasks, epics E1-E8): `docs/research/ai-agent/` (`TASKS.md`, `tasks.json`). One plan per workstream here; each lists what is done (as built) and the remaining steps.

| Plan | Workstream | Done now | Next |
| --- | --- | --- | --- |
| [A01](A01-providers-gemini-groq.md) | Gemini primary, Groq backup | AI-01..07, AI-09..13 | AI-08 live vision rehearsal (needs key + real photos) |
| [A02](A02-agent-loop-and-context.md) | Agent loop and context | AI-14..18, bilingual replies | AI-19 thinking level, AI-20 sessions in Postgres, AI-21 prepare_checkout |
| [A03](A03-search-and-rag.md) | Search and RAG | AI-26..31 | AI-32 embedding bake-off, AI-33/34 hybrid search, AI-35 KB |
| [A04](A04-security-and-ap2.md) | Security and AP2 | AI-37, AI-38 (reason), AI-39 red-team, AI-40, AI-41, AI-75..77 | AI-42 intent match, AI-78 classifier measurement |
| [A05](A05-inspector-vision.md) | Inspector | AI-57 (3-sample agreement), AI-13 (backup fails closed) | AI-56 reference image, AI-58 labeled photo set (needs real photos) |
| [A06](A06-evals-and-observability.md) | Evals and observability | AI-46 harness, AI-49 llm_calls, AI-50, AI-52, AI-54 | live eval run (needs key), AI-51, AI-53 CI gate |
| [A07](A07-api-and-backend.md) | API and backend for the AI | AI-75 replay fix | AI-63 input validation, AI-64 error contract, AI-69 LLM status, AI-71 inspection API, AI-73 Zod sync |
| [A08](A08-product-research.md) | Product research and cross-shop offers | AI-79..82 (engine, tool, API, chat card) | AI-87 no-silent-switch guard, AI-84 eval cases, AI-85 cross-session trust, AI-83 table action, AI-86 third shop, AI-88 demo |

## Every task and its plan (81 of 88 done)

One plan per task in `tasks/` (writing-plans format: failing test first, real code, commit). Source of truth for status: `docs/research/ai-agent/tasks.json` (`python3 tasks_tool.py render`).

| ID | Status | Tier | Epic | Title | Plan |
| --- | --- | --- | --- | --- | --- |
| AI-01 | done | critical | E1 | LLM error taxonomy: retryable vs fatal | - |
| AI-02 | done | critical | E1 | Config: Groq backup settings and .env.example | - |
| AI-03 | done | critical | E1 | GroqLLM adapter with history conversion | - |
| AI-04 | done | critical | E1 | FallbackLLM with circuit breaker, wired in make_llm | - |
| AI-05 | done | critical | E1 | Per-call timeouts and latency budget | - |
| AI-06 | done | critical | E1 | Fault injection flags and demo runbook for the fallback | - |
| AI-07 | done | critical | E1 | Groq tests: offline unit, fault injection, live smoke | - |
| AI-08 | partial | P0 | E1 | Inspector rehearsal on Groq vision (preview model) | [plan](tasks/AI-08-inspector-groq-vision-rehearsal.md) |
| AI-09 | done | P1 | E1 | Pin a chat session to the backup after a mid-loop switch | - |
| AI-10 | done | P1 | E1 | Token budget for the backup (Groq free-tier TPM) | [plan](tasks/AI-10-groq-token-budget.md) |
| AI-11 | done | P1 | E1 | UI badge: 'backup model' when Groq answered | - |
| AI-12 | done | critical | E1 | README: models, providers, real vs mocked AI parts | - |
| AI-13 | done | P1 | E1 | Vision verdicts from a non-primary model fail closed | [plan](tasks/AI-13-degraded-verdict-fails-closed.md) |
| AI-14 | done | critical | E2 | Tbilisi clock helper and a <state> block every turn | - |
| AI-15 | done | critical | E2 | Rewrite tool descriptions: what, when, prerequisite, returns, errors | - |
| AI-16 | done | P0 | E2 | Deterministic pre-purchase check before request_purchase | - |
| AI-17 | done | P0 | E2 | Reply language: English replies in English UI mode | - |
| AI-18 | done | P1 | E2 | Observation masking of old tool results | - |
| AI-19 | done | P1 | E2 | Thinking level for the tool loop | [plan](tasks/AI-19-thinking-level-tool-loop.md) |
| AI-20 | done | P1 | E2 | Persist chat sessions in Postgres | [plan](tasks/AI-20-persist-chat-sessions.md) |
| AI-21 | done | P1 | E2 | prepare_checkout: one tool for reserve + checkout | [plan](tasks/AI-21-prepare-checkout-tool.md) |
| AI-22 | done | P1 | E2 | Summarization compaction for long chats | [plan](tasks/AI-22-summarization-compaction.md) |
| AI-23 | partial | P1 | E2 | Georgian quality eval: prompt language and Gemini vs Groq | [plan](tasks/AI-23-georgian-quality-eval.md) |
| AI-24 | done | P2 | E2 | SSE stream for steps and reply text | [plan](tasks/AI-24-sse-stream-steps.md) |
| AI-25 | done | P2 | E2 | User preferences memory (explicit, allowlisted) | [plan](tasks/AI-25-user-preferences-memory.md) |
| AI-26 | done | critical | E3 | Georgian-aware scored product search (stems, aliases, ranking) | - |
| AI-27 | done | P0 | E3 | 30-query retrieval golden set as a pytest | - |
| AI-28 | done | P0 | E3 | category and color filters on search_products | - |
| AI-29 | done | P0 | E3 | Promo terms tool for the agent (typed fields only) | - |
| AI-30 | done | P0 | E3 | Untrusted-text wrapper: provenance tags + datamarking (spotlighting) | - |
| AI-31 | done | P0 | E3 | FAQ stopgap in the system prompt (5 items, ka + en) | - |
| AI-32 | partial | P1 | E3 | Embedding bake-off on the golden set | [plan](tasks/AI-32-embedding-bakeoff.md) |
| AI-33 | done | P1 | E3 | product_index table: pgvector halfvec + pg_trgm | [plan](tasks/AI-33-product-index-table.md) |
| AI-34 | done | P1 | E3 | Hybrid search (trigram + vector, RRF) with fallback | [plan](tasks/AI-34-hybrid-search.md) |
| AI-35 | done | P1 | E3 | Knowledge base with citations: answer_question tool | [plan](tasks/AI-35-knowledge-base-citations.md) |
| AI-36 | done | P1 | E3 | KB faithfulness judge in CI | [plan](tasks/AI-36-kb-faithfulness-judge.md) |
| AI-37 | done | critical | E4 | Normalize and sanitize every merchant string | - |
| AI-38 | partial | critical | E4 | No raw merchant text in reasons; category as a Literal | [plan](tasks/AI-38-category-literal.md) |
| AI-39 | done | P0 | E4 | Red-team suite with attack success rate (ka + en) | [plan](tasks/AI-39-red-team-suite.md) |
| AI-40 | done | critical | E4 | Kill switch and spend-velocity caps | - |
| AI-41 | done | critical | E4 | AP2 fixes: human_present mode, jti replay protection, conformance table | - |
| AI-42 | done | P1 | E4 | Intent-match rule (P12): checkout must match what the user asked for | [plan](tasks/AI-42-intent-match-rule-p12.md) |
| AI-43 | done | P1 | E4 | Plan-commit step: reject out-of-plan merchants and products | [plan](tasks/AI-43-plan-commit-step.md) |
| AI-44 | done | P1 | E4 | verify_bundle checks closed mandates; UI 'Verify evidence' button | [plan](tasks/AI-44-verify-evidence-button.md) |
| AI-45 | done | P1 | E4 | Plain-text rendering and length caps for LLM-derived UI strings | [plan](tasks/AI-45-plain-text-and-length-caps.md) |
| AI-46 | done | P0 | E6 | Agent golden set: 12 cases against real Gemini, deterministic graders | [plan](tasks/AI-46-agent-golden-set.md) |
| AI-47 | done | P2 | E4 | Pin merchant MCP tool-schema hashes | [plan](tasks/AI-47-pin-merchant-tool-schemas.md) |
| AI-48 | done | P2 | E4 | Audit chain head anchoring and signed checkpoints | [plan](tasks/AI-48-audit-head-anchoring.md) |
| AI-49 | done | P0 | E6 | llm_calls table: tokens, latency, cost, provider per call | [plan](tasks/AI-49-llm-calls-table.md) |
| AI-50 | done | critical | E6 | Prompt hash and provider/model in audit entries | - |
| AI-51 | done | P1 | E6 | Expand evals to 30 cases with a pass^3 report | [plan](tasks/AI-51-evals-30-cases-pass3.md) |
| AI-52 | done | P1 | E6 | Eval cases: forced failover and mandate-widening pressure | [plan](tasks/AI-52-evals-failover-and-widening.md) |
| AI-53 | done | P1 | E6 | CI eval gate with a stored baseline | [plan](tasks/AI-53-ci-eval-gate.md) |
| AI-54 | done | P1 | E6 | Per-order LLM cost and session budget | [plan](tasks/AI-54-order-cost-and-session-budget.md) |
| AI-55 | done | P2 | E6 | Optional OpenTelemetry GenAI export | [plan](tasks/AI-55-otel-genai-export.md) |
| AI-56 | partial | P0 | E5 | Inspector: send the catalog reference image with the delivery photo | [plan](tasks/AI-56-inspector-reference-image.md) |
| AI-57 | done | P0 | E5 | 3-sample agreement before capture (and 2 before auto-cancel) | - |
| AI-58 | partial | P0 | E5 | Labeled photo set and Inspector metrics script | [plan](tasks/AI-58-labeled-photo-set-and-metrics.md) |
| AI-59 | done | P1 | E5 | Perceptual hash for reused or edited photos | [plan](tasks/AI-59-perceptual-hash-duplicates.md) |
| AI-60 | done | P1 | E5 | Text-in-image flag routes to human review | [plan](tasks/AI-60-text-in-image-flag.md) |
| AI-61 | done | P2 | E5 | EXIF and provenance soft signals | [plan](tasks/AI-61-exif-provenance-soft-signals.md) |
| AI-62 | done | P2 | E5 | Cross-model second opinion for high-value captures | [plan](tasks/AI-62-cross-model-second-opinion.md) |
| AI-63 | done | critical | E7 | Chat input validation: message length, session id pattern | [plan](tasks/AI-63-chat-input-validation.md) |
| AI-64 | done | P0 | E7 | Chat error contract: error_kind and retryable in the chat reply | [plan](tasks/AI-64-chat-error-contract.md) |
| AI-65 | done | P1 | E7 | Admin token for /api/admin/* and /api/demo/* | [plan](tasks/AI-65-admin-token.md) |
| AI-66 | done | P1 | E7 | Chat rate limit per session and per client | [plan](tasks/AI-66-chat-rate-limit.md) |
| AI-67 | done | P1 | E7 | Session TTL and memory cleanup | [plan](tasks/AI-67-session-ttl-cleanup.md) |
| AI-68 | done | P1 | E7 | Chat history and reset API | [plan](tasks/AI-68-chat-history-and-reset.md) |
| AI-69 | done | P0 | E7 | LLM status in /api/health and a header indicator | [plan](tasks/AI-69-llm-status-health.md) |
| AI-70 | done | P1 | E7 | Usage API and cost widget | [plan](tasks/AI-70-usage-api-cost-widget.md) |
| AI-71 | done | P0 | E7 | Inspection detail API: samples, agreement, provider | [plan](tasks/AI-71-inspection-detail-api.md) |
| AI-72 | done | P2 | E7 | Product and promo detail endpoints for the UI (sanitized) | [plan](tasks/AI-72-product-promo-detail.md) |
| AI-73 | done | P0 | E7 | Zod schema sync and live contract test for the new API fields | [plan](tasks/AI-73-zod-sync-live-contract.md) |
| AI-74 | done | P1 | E7 | API reference for the AI endpoints | [plan](tasks/AI-74-api-reference-tags.md) |
| AI-75 | done | critical | E4 | One order per signed checkout (replay creates two holds) | [plan](tasks/AI-75-one-order-per-checkout.md) |
| AI-76 | done | P0 | E4 | Close the 12 filter gaps the red-team found | [plan](tasks/AI-76-close-filter-gaps.md) |
| AI-77 | done | P0 | E4 | Remove the 4 filter false positives | [plan](tasks/AI-77-remove-filter-false-positives.md) |
| AI-78 | partial | P1 | E4 | Enable the LLM classifier for prose that passes the regex and measure it | [plan](tasks/AI-78-enable-injection-classifier.md) |
| AI-79 | done | critical | E8 | Research engine: same or equivalent product at other shops, ranked | - |
| AI-80 | done | critical | E8 | research_product agent tool, prompt step and audit | - |
| AI-81 | done | P0 | E8 | GET /api/products/research and merchant profiles (local vs abroad) | - |
| AI-82 | done | P0 | E8 | Research card in the chat with 'ask the agent to buy this instead' | - |
| AI-83 | done | P1 | E8 | 'Research this' action on the comparison table | - |
| AI-84 | done | P1 | E8 | Eval cases for research: offer the local honest equivalent, never switch silently | - |
| AI-85 | done | P1 | E8 | Trust signals across sessions from the audit log | - |
| AI-86 | done | P2 | E8 | More shops: a third local merchant MCP server | - |
| AI-87 | done | P0 | E8 | No-silent-switch guard: the agent asks before buying the alternative | - |
| AI-88 | done | P0 | E8 | Product research: README, audit label, demo script | - |

Epics: E1 LLM providers and resilience (Gemini + Groq); E2 Agent loop and context engineering; E3 Retrieval and product search (RAG); E4 Agent security and AP2; E5 Inspector (vision) reliability; E6 Evals and observability; E7 API and backend for the AI; E8 Product research and cross-shop offers.

## What changed in the code (2026-12-05)

- `agent/llm.py`: error taxonomy (`LLMError.kind`, `.retryable`), `GroqLLM`, `FallbackLLM` (circuit breaker, per-call timeout, fault injection), `last_call()`.
- `agent/shopper.py`: new system prompt (rules, process, language, FAQ), 7 tools with five-part descriptions, `get_promo_terms`, `category`/`color` filters, pre-purchase check, `detect_language`, audit fields `provider`/`model`/`prompt_sha`.
- `agent/context.py` (state block + observation masking), `agent/spotlight.py` (per-session markers), `agent/prompt_version.py`, `util/clock.py` (Asia/Tbilisi).
- `agent/inspector.py`: N samples (`INSPECTOR_SAMPLES`, default 3) aggregated by agreement; verdict audit carries samples, agreement, provider, model, prompt hash.
- `merchants/core.py`: Georgian-aware scored search, aliases, typo tolerance, filters.
- `policy/injection.py`: `normalize()` (NFKC, zero-width, bidi, confusables, mixed script) and typed-field scanning; `policy/rules.py`: K1, V1, no merchant text echoed in reasons; `policy/gateway.py`: P8 on typed fields, AP2 `human_present` + one-time payment mandate.
- `ap2/mandates.py`: `jti` on every JWT, `consume_payment_mandate`.
- `orchestrator/app.py`: `lang` on `/api/chat`, `POST /api/admin/payments` (kill switch, audited), `/api/health` shows `llm_fallback` and `payments_enabled`.
- Frontend: chat sends the UI language, "backup model" badge, kill-switch card on the review page, V1/K1 rows in the policy panel.

## Settings added (`backend/.env.example`)

`LLM_FALLBACK_PROVIDER`, `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_VISION_MODEL`, `GROQ_CLASSIFIER_MODEL`, `LLM_CALL_TIMEOUT_S`, `LLM_BREAKER_FAILURES`, `LLM_BREAKER_COOLDOWN_S`, `LLM_FORCE_FALLBACK`, `LLM_FAULT_INJECT`, `PAYMENTS_ENABLED`, `MAX_SPEND_PER_HOUR`, `MAX_SPEND_PER_DAY`, `INSPECTOR_SAMPLES`.

## Verify everything

```bash
cd backend && uv run ruff check . && uv run pytest -q            # needs `supabase start`
cd frontend && npm run build && npm run lint && npx vitest run
cd backend && uv run python -m scripts.check_llm --provider groq  # with GROQ_API_KEY in .env.local
```
