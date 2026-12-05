# DARAJI AI agent improvement plan

Generated from `tasks.json` by `tasks_tool.py render` (2026-12-05). Edit the JSON, not this file.
Assignee: Lazare. Provider decision: Gemini primary, Groq backup.

Research behind every task: `00-current-state.md` (baseline), `01` architecture and context, `02` RAG and retrieval, `03` security and AP2, `04` evals, observability and vision, `05` Groq fallback.

## Tiers

| Tier | Meaning | Tasks | Effort (h, rough) |
| --- | --- | --- | --- |
| critical | Critical path before the demo (Sun 6 Dec, done by 13:00 Tbilisi, video + repo due 15:00) | 20 | 30 |
| P0 | Before the demo if time allows, after every critical task is done | 24 | 36 |
| P1 | Soon after the hackathon (finals prep, week of 7 Dec) | 35 | 69 |
| P2 | Later, product hardening | 9 | 19 |

Reality check: the critical tier alone is about 30 hours of work. One person cannot finish it before the 15:00 deadline; split it with Nika (backend owner) or cut from the bottom of the critical path. Never cut: Policy independence, audit log, one failure scenario, human approval.

## Critical path (in dependency order)

1. **AI-01** LLM error taxonomy: retryable vs fatal (S)
2. **AI-02** Config: Groq backup settings and .env.example (S)
3. **AI-03** GroqLLM adapter with history conversion (M)
4. **AI-04** FallbackLLM with circuit breaker, wired in make_llm (M)
5. **AI-05** Per-call timeouts and latency budget (S)
6. **AI-06** Fault injection flags and demo runbook for the fallback (S)
7. **AI-50** Prompt hash and provider/model in audit entries (S)
8. **AI-07** Groq tests: offline unit, fault injection, live smoke (M)
9. **AI-12** README: models, providers, real vs mocked AI parts (S)
10. **AI-14** Tbilisi clock helper and a <state> block every turn (S)
11. **AI-15** Rewrite tool descriptions: what, when, prerequisite, returns, errors (S)
12. **AI-26** Georgian-aware scored product search (stems, aliases, ranking) (S)
13. **AI-37** Normalize and sanitize every merchant string (M)
14. **AI-38** No raw merchant text in reasons; category as a Literal (S)
15. **AI-40** Kill switch and spend-velocity caps (S)
16. **AI-41** AP2 fixes: human_present mode, jti replay protection, conformance table (S)
17. **AI-75** One order per signed checkout (replay creates two holds) (S)
18. **AI-63** Chat input validation: message length, session id pattern (S)
19. **AI-79** Research engine: same or equivalent product at other shops, ranked (M)
20. **AI-80** research_product agent tool, prompt step and audit (S)

## All tasks

| ID | Status | Tier | Epic | Title | Effort | Area | Depends | Plan |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AI-01 | done | critical | E1 | LLM error taxonomy: retryable vs fatal | S | backend | - | - |
| AI-02 | done | critical | E1 | Config: Groq backup settings and .env.example | S | backend | - | - |
| AI-03 | done | critical | E1 | GroqLLM adapter with history conversion | M | backend | AI-01, AI-02 | - |
| AI-04 | done | critical | E1 | FallbackLLM with circuit breaker, wired in make_llm | M | backend | AI-03 | - |
| AI-05 | done | critical | E1 | Per-call timeouts and latency budget | S | backend | AI-01 | - |
| AI-06 | done | critical | E1 | Fault injection flags and demo runbook for the fallback | S | backend | AI-04 | - |
| AI-07 | done | critical | E1 | Groq tests: offline unit, fault injection, live smoke | M | backend | AI-04, AI-50 | - |
| AI-12 | done | critical | E1 | README: models, providers, real vs mocked AI parts | S | docs | - | - |
| AI-14 | done | critical | E2 | Tbilisi clock helper and a <state> block every turn | S | backend | - | - |
| AI-15 | done | critical | E2 | Rewrite tool descriptions: what, when, prerequisite, returns, errors | S | backend | - | - |
| AI-26 | done | critical | E3 | Georgian-aware scored product search (stems, aliases, ranking) | S | backend | - | - |
| AI-37 | done | critical | E4 | Normalize and sanitize every merchant string | M | backend | - | - |
| AI-38 | partial | critical | E4 | No raw merchant text in reasons; category as a Literal | S | backend | - | [plan](../../plans/ai/tasks/AI-38-category-literal.md) |
| AI-40 | done | critical | E4 | Kill switch and spend-velocity caps | S | fullstack | - | - |
| AI-41 | done | critical | E4 | AP2 fixes: human_present mode, jti replay protection, conformance table | S | backend | - | - |
| AI-50 | done | critical | E6 | Prompt hash and provider/model in audit entries | S | backend | AI-04 | - |
| AI-63 | done | critical | E7 | Chat input validation: message length, session id pattern | S | backend | - | [plan](../../plans/ai/tasks/AI-63-chat-input-validation.md) |
| AI-75 | done | critical | E4 | One order per signed checkout (replay creates two holds) | S | backend | - | [plan](../../plans/ai/tasks/AI-75-one-order-per-checkout.md) |
| AI-79 | done | critical | E8 | Research engine: same or equivalent product at other shops, ranked | M | backend | - | - |
| AI-80 | done | critical | E8 | research_product agent tool, prompt step and audit | S | backend | AI-79 | - |
| AI-08 | partial | P0 | E1 | Inspector rehearsal on Groq vision (preview model) | S | backend | AI-03 | [plan](../../plans/ai/tasks/AI-08-inspector-groq-vision-rehearsal.md) |
| AI-16 | done | P0 | E2 | Deterministic pre-purchase check before request_purchase | S | backend | - | - |
| AI-17 | done | P0 | E2 | Reply language: English replies in English UI mode | S | fullstack | AI-14 | - |
| AI-27 | done | P0 | E3 | 30-query retrieval golden set as a pytest | S | backend | AI-26 | - |
| AI-28 | done | P0 | E3 | category and color filters on search_products | S | backend | AI-26 | - |
| AI-29 | done | P0 | E3 | Promo terms tool for the agent (typed fields only) | S | backend | - | - |
| AI-30 | done | P0 | E3 | Untrusted-text wrapper: provenance tags + datamarking (spotlighting) | S | backend | - | - |
| AI-31 | done | P0 | E3 | FAQ stopgap in the system prompt (5 items, ka + en) | S | backend | - | - |
| AI-39 | done | P0 | E4 | Red-team suite with attack success rate (ka + en) | M | backend | AI-37 | [plan](../../plans/ai/tasks/AI-39-red-team-suite.md) |
| AI-46 | done | P0 | E6 | Agent golden set: 12 cases against real Gemini, deterministic graders | M | backend | - | [plan](../../plans/ai/tasks/AI-46-agent-golden-set.md) |
| AI-49 | done | P0 | E6 | llm_calls table: tokens, latency, cost, provider per call | M | backend+db | - | [plan](../../plans/ai/tasks/AI-49-llm-calls-table.md) |
| AI-56 | partial | P0 | E5 | Inspector: send the catalog reference image with the delivery photo | S | backend | - | [plan](../../plans/ai/tasks/AI-56-inspector-reference-image.md) |
| AI-57 | done | P0 | E5 | 3-sample agreement before capture (and 2 before auto-cancel) | M | backend | AI-05 | - |
| AI-58 | partial | P0 | E5 | Labeled photo set and Inspector metrics script | M | backend | - | [plan](../../plans/ai/tasks/AI-58-labeled-photo-set-and-metrics.md) |
| AI-64 | done | P0 | E7 | Chat error contract: error_kind and retryable in the chat reply | S | fullstack | AI-01 | [plan](../../plans/ai/tasks/AI-64-chat-error-contract.md) |
| AI-69 | done | P0 | E7 | LLM status in /api/health and a header indicator | S | fullstack | AI-04 | [plan](../../plans/ai/tasks/AI-69-llm-status-health.md) |
| AI-71 | done | P0 | E7 | Inspection detail API: samples, agreement, provider | S | fullstack | AI-57 | [plan](../../plans/ai/tasks/AI-71-inspection-detail-api.md) |
| AI-73 | done | P0 | E7 | Zod schema sync and live contract test for the new API fields | S | frontend | AI-69, AI-71 | [plan](../../plans/ai/tasks/AI-73-zod-sync-live-contract.md) |
| AI-76 | done | P0 | E4 | Close the 12 filter gaps the red-team found | M | backend | AI-37 | [plan](../../plans/ai/tasks/AI-76-close-filter-gaps.md) |
| AI-77 | done | P0 | E4 | Remove the 4 filter false positives | S | backend | AI-76 | [plan](../../plans/ai/tasks/AI-77-remove-filter-false-positives.md) |
| AI-81 | done | P0 | E8 | GET /api/products/research and merchant profiles (local vs abroad) | S | backend | AI-79 | - |
| AI-82 | done | P0 | E8 | Research card in the chat with 'ask the agent to buy this instead' | S | frontend | AI-80 | - |
| AI-87 | done | P0 | E8 | No-silent-switch guard: the agent asks before buying the alternative | S | backend | AI-80 | - |
| AI-88 | done | P0 | E8 | Product research: README, audit label, demo script | S | docs | AI-82 | - |
| AI-09 | done | P1 | E1 | Pin a chat session to the backup after a mid-loop switch | S | backend | AI-04 | - |
| AI-10 | done | P1 | E1 | Token budget for the backup (Groq free-tier TPM) | M | backend | AI-04, AI-18 | [plan](../../plans/ai/tasks/AI-10-groq-token-budget.md) |
| AI-11 | done | P1 | E1 | UI badge: 'backup model' when Groq answered | S | frontend | AI-04 | - |
| AI-13 | done | P1 | E1 | Vision verdicts from a non-primary model fail closed | S | backend | AI-04 | [plan](../../plans/ai/tasks/AI-13-degraded-verdict-fails-closed.md) |
| AI-18 | done | P1 | E2 | Observation masking of old tool results | S | backend | AI-14 | - |
| AI-19 | done | P1 | E2 | Thinking level for the tool loop | S | backend | AI-49 | [plan](../../plans/ai/tasks/AI-19-thinking-level-tool-loop.md) |
| AI-20 | done | P1 | E2 | Persist chat sessions in Postgres | M | backend+db | - | [plan](../../plans/ai/tasks/AI-20-persist-chat-sessions.md) |
| AI-21 | done | P1 | E2 | prepare_checkout: one tool for reserve + checkout | M | backend | AI-15 | [plan](../../plans/ai/tasks/AI-21-prepare-checkout-tool.md) |
| AI-22 | done | P1 | E2 | Summarization compaction for long chats | M | backend | AI-18 | [plan](../../plans/ai/tasks/AI-22-summarization-compaction.md) |
| AI-23 | partial | P1 | E2 | Georgian quality eval: prompt language and Gemini vs Groq | M | backend | AI-46 | [plan](../../plans/ai/tasks/AI-23-georgian-quality-eval.md) |
| AI-32 | partial | P1 | E3 | Embedding bake-off on the golden set | S | backend | AI-27 | [plan](../../plans/ai/tasks/AI-32-embedding-bakeoff.md) |
| AI-33 | done | P1 | E3 | product_index table: pgvector halfvec + pg_trgm | M | db | AI-32 | [plan](../../plans/ai/tasks/AI-33-product-index-table.md) |
| AI-34 | done | P1 | E3 | Hybrid search (trigram + vector, RRF) with fallback | M | backend | AI-33 | [plan](../../plans/ai/tasks/AI-34-hybrid-search.md) |
| AI-35 | done | P1 | E3 | Knowledge base with citations: answer_question tool | M | fullstack | AI-33 | [plan](../../plans/ai/tasks/AI-35-knowledge-base-citations.md) |
| AI-36 | done | P1 | E3 | KB faithfulness judge in CI | S | backend | AI-35 | [plan](../../plans/ai/tasks/AI-36-kb-faithfulness-judge.md) |
| AI-42 | done | P1 | E4 | Intent-match rule (P12): checkout must match what the user asked for | M | backend | - | [plan](../../plans/ai/tasks/AI-42-intent-match-rule-p12.md) |
| AI-43 | done | P1 | E4 | Plan-commit step: reject out-of-plan merchants and products | M | backend | AI-39 | [plan](../../plans/ai/tasks/AI-43-plan-commit-step.md) |
| AI-44 | done | P1 | E4 | verify_bundle checks closed mandates; UI 'Verify evidence' button | M | fullstack | AI-41 | [plan](../../plans/ai/tasks/AI-44-verify-evidence-button.md) |
| AI-45 | done | P1 | E4 | Plain-text rendering and length caps for LLM-derived UI strings | S | frontend | - | [plan](../../plans/ai/tasks/AI-45-plain-text-and-length-caps.md) |
| AI-51 | done | P1 | E6 | Expand evals to 30 cases with a pass^3 report | M | backend | AI-46, AI-49 | [plan](../../plans/ai/tasks/AI-51-evals-30-cases-pass3.md) |
| AI-52 | done | P1 | E6 | Eval cases: forced failover and mandate-widening pressure | S | backend | AI-46, AI-06 | [plan](../../plans/ai/tasks/AI-52-evals-failover-and-widening.md) |
| AI-53 | done | P1 | E6 | CI eval gate with a stored baseline | M | devops | AI-51 | [plan](../../plans/ai/tasks/AI-53-ci-eval-gate.md) |
| AI-54 | done | P1 | E6 | Per-order LLM cost and session budget | S | fullstack | AI-49 | [plan](../../plans/ai/tasks/AI-54-order-cost-and-session-budget.md) |
| AI-59 | done | P1 | E5 | Perceptual hash for reused or edited photos | M | backend+db | - | [plan](../../plans/ai/tasks/AI-59-perceptual-hash-duplicates.md) |
| AI-60 | done | P1 | E5 | Text-in-image flag routes to human review | S | backend | - | [plan](../../plans/ai/tasks/AI-60-text-in-image-flag.md) |
| AI-65 | done | P1 | E7 | Admin token for /api/admin/* and /api/demo/* | S | fullstack | - | [plan](../../plans/ai/tasks/AI-65-admin-token.md) |
| AI-66 | done | P1 | E7 | Chat rate limit per session and per client | S | backend | - | [plan](../../plans/ai/tasks/AI-66-chat-rate-limit.md) |
| AI-67 | done | P1 | E7 | Session TTL and memory cleanup | S | backend | - | [plan](../../plans/ai/tasks/AI-67-session-ttl-cleanup.md) |
| AI-68 | done | P1 | E7 | Chat history and reset API | M | fullstack | AI-20 | [plan](../../plans/ai/tasks/AI-68-chat-history-and-reset.md) |
| AI-70 | done | P1 | E7 | Usage API and cost widget | M | fullstack | AI-49 | [plan](../../plans/ai/tasks/AI-70-usage-api-cost-widget.md) |
| AI-74 | done | P1 | E7 | API reference for the AI endpoints | S | docs | - | [plan](../../plans/ai/tasks/AI-74-api-reference-tags.md) |
| AI-78 | partial | P1 | E4 | Enable the LLM classifier for prose that passes the regex and measure it | S | backend | AI-49 | [plan](../../plans/ai/tasks/AI-78-enable-injection-classifier.md) |
| AI-83 | done | P1 | E8 | 'Research this' action on the comparison table | S | frontend | AI-81, AI-82 | - |
| AI-84 | done | P1 | E8 | Eval cases for research: offer the local honest equivalent, never switch silently | S | backend | AI-80, AI-46 | - |
| AI-85 | done | P1 | E8 | Trust signals across sessions from the audit log | M | backend | AI-79 | - |
| AI-24 | done | P2 | E2 | SSE stream for steps and reply text | M | fullstack | - | [plan](../../plans/ai/tasks/AI-24-sse-stream-steps.md) |
| AI-25 | done | P2 | E2 | User preferences memory (explicit, allowlisted) | M | backend+db | AI-20 | [plan](../../plans/ai/tasks/AI-25-user-preferences-memory.md) |
| AI-47 | done | P2 | E4 | Pin merchant MCP tool-schema hashes | S | backend | - | [plan](../../plans/ai/tasks/AI-47-pin-merchant-tool-schemas.md) |
| AI-48 | done | P2 | E4 | Audit chain head anchoring and signed checkpoints | S | backend | - | [plan](../../plans/ai/tasks/AI-48-audit-head-anchoring.md) |
| AI-55 | done | P2 | E6 | Optional OpenTelemetry GenAI export | M | backend | AI-49 | [plan](../../plans/ai/tasks/AI-55-otel-genai-export.md) |
| AI-61 | done | P2 | E5 | EXIF and provenance soft signals | S | backend | - | [plan](../../plans/ai/tasks/AI-61-exif-provenance-soft-signals.md) |
| AI-62 | done | P2 | E5 | Cross-model second opinion for high-value captures | M | backend | AI-08, AI-57 | [plan](../../plans/ai/tasks/AI-62-cross-model-second-opinion.md) |
| AI-72 | done | P2 | E7 | Product and promo detail endpoints for the UI (sanitized) | S | fullstack | - | [plan](../../plans/ai/tasks/AI-72-product-promo-detail.md) |
| AI-86 | done | P2 | E8 | More shops: a third local merchant MCP server | M | backend | AI-79 | - |

## E1 LLM providers and resilience (Gemini + Groq)

Gemini stays primary; Groq becomes the backup behind one interface, with a circuit breaker, timeouts, fault injection for the demo and an audit of which provider answered. Research: 05-groq-fallback.md, 04 section 5.

### AI-01 LLM error taxonomy: retryable vs fatal

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** GROQ-01, LLM-01  
**Depends on:** none

**Why**

The fallback can only decide 'switch to Groq' if errors say whether the provider is unavailable (429 after retries, 5xx, timeout, connection) or the request itself is bad (401/403, invalid JSON, refusal). Today every failure is one LLMError with a Georgian message.

**Steps**

1. Add `kind` (unavailable | refused | truncated | invalid | auth) and `retryable: bool` to LLMError, or subclasses LLMUnavailable/LLMRefused/LLMTruncated/LLMInvalid that inherit LLMError so existing `except LLMError` keeps working.
2. Tag every raise in GeminiLLM._generate, _candidate, json_from_images and the anthropic LLM class.
3. Keep the Georgian user-facing message unchanged.
4. Extend tests: 429 after retries and 503 -> unavailable/retryable; 401 -> auth/not retryable; SAFETY finish -> refused; MAX_TOKENS -> truncated; bad JSON -> invalid.

**Acceptance criteria**

- [ ] All existing LLM tests pass unchanged
- [ ] New tests cover each kind
- [ ] Refusal and invalid JSON are never retryable
- [ ] ruff clean

**Files**

- `backend/src/daraji_backend/agent/llm.py`
- `backend/tests/test_llm_errors.py`
- `backend/tests/test_llm_gemini.py`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#5
- docs/research/ai-agent/04-evals-observability-and-vision.md#4

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-02 Config: Groq backup settings and .env.example

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** GROQ-02  
**Depends on:** none

**Why**

Settings must load the backup provider from .env.local only; the repo is public.

**Steps**

1. Add LLM_FALLBACK_PROVIDER ("" | groq), GROQ_API_KEY, GROQ_MODEL (default openai/gpt-oss-120b), GROQ_VISION_MODEL, GROQ_CLASSIFIER_MODEL (default openai/gpt-oss-20b), LLM_CALL_TIMEOUT_S (12), LLM_BREAKER_FAILURES (3), LLM_BREAKER_COOLDOWN_S (30).
2. Re-check every Groq model id on console.groq.com/docs/models before writing defaults (research flagged that model ids were read through a summarizing fetch).
3. Add all vars to backend/.env.example with empty secrets and a comment block.
4. Test: empty LLM_FALLBACK_PROVIDER disables the backup; keys are never in repr/logs.

**Acceptance criteria**

- [ ] Vars load from .env.local
- [ ] Empty value = disabled
- [ ] No key value committed
- [ ] Config test passes

**Files**

- `backend/src/daraji_backend/config.py`
- `backend/.env.example`
- `backend/tests/test_config.py`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#5.1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-03 GroqLLM adapter with history conversion

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** critical · **Effort:** M · **Area:** backend  
**Research ids:** GROQ-03, ARCH-15  
**Depends on:** AI-01, AI-02

**Why**

The Shopper and Inspector speak one interface (chat -> content blocks + stop_reason; json_from_images -> dict). Groq uses the OpenAI chat-completions format, so the Anthropic-shaped history must convert: tool_use -> assistant tool_calls, tool_result -> role 'tool' with tool_call_id. Gemini's GeminiContent.raw (thought signatures) cannot be replayed and must be rebuilt from blocks.

**Steps**

1. Add the official `groq` SDK (verify current version on PyPI) via `uv add groq`.
2. Implement GroqLLM.chat: convert system + messages + tools to OpenAI format; map response tool_calls back to SimpleNamespace blocks (type tool_use, id, name, input) and finish_reason to stop_reason (tool_calls -> tool_use, length -> max_tokens, stop -> end_turn).
3. Ignore GeminiContent.raw when converting; rebuild from the text/tool_use blocks.
4. Implement json_from_images with response_format json_schema strict on the vision model; enforce the image-count cap; base64 data URLs.
5. Map Groq errors to the AI-01 taxonomy (429 with retry-after, 5xx, 413 too large, 401).

**Acceptance criteria**

- [ ] Round trip with a fake client: tool call -> tool result -> final text
- [ ] A history recorded on Gemini (with raw) converts without error
- [ ] Strict json_schema request sent for the Inspector schema
- [ ] Error mapping tests green

**Files**

- `backend/src/daraji_backend/agent/llm.py`
- `backend/pyproject.toml`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#5.2
- docs/research/ai-agent/01-agent-architecture-and-context.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-04 FallbackLLM with circuit breaker, wired in make_llm

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** critical · **Effort:** M · **Area:** backend  
**Research ids:** GROQ-04, LLM-02  
**Depends on:** AI-03

**Why**

If Gemini hits the free-tier quota mid-demo, the agent must keep working on Groq instead of showing 'agent unavailable'.

**Steps**

1. FallbackLLM(primary, backup) implements chat and json_from_images; on a retryable error from primary, call backup; non-retryable errors propagate.
2. Circuit breaker: after LLM_BREAKER_FAILURES consecutive unavailable errors skip primary for LLM_BREAKER_COOLDOWN_S, then probe once.
3. When a backup is configured build GeminiLLM with retries=1 and do not sleep on long 429 retry hints; switch instead.
4. make_llm returns FallbackLLM when LLM_FALLBACK_PROVIDER=groq; expose `last_provider`/`last_model` for audit.
5. If both fail, raise one LLMError with a clear Georgian message.

**Acceptance criteria**

- [ ] Primary 429 -> backup answers within the call timeout
- [ ] Refusal never triggers fallback
- [ ] Breaker opens after N failures and probes after cooldown (tests with a fake clock)
- [ ] Without Groq config behaviour is identical to today

**Files**

- `backend/src/daraji_backend/agent/llm.py`
- `backend/src/daraji_backend/orchestrator/app.py`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#5.3
- docs/research/ai-agent/04-evals-observability-and-vision.md#5

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-05 Per-call timeouts and latency budget

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** LLM-04  
**Depends on:** AI-01

**Why**

A hung call blocks a chat turn on stage. Gemini has a 30 s HTTP timeout and up to 3 retries with sleeps; worst case is over a minute.

**Steps**

1. Wrap each provider call in asyncio.wait_for(LLM_CALL_TIMEOUT_S); a timeout is `unavailable` (retryable).
2. Cap total retry sleep per call when a backup exists.
3. After a rehearsal, read p95 latency from llm_calls (AI-49) or logs and note it in the runbook.

**Acceptance criteria**

- [ ] A fake slow client times out at the configured value and falls back
- [ ] p95 per step recorded after rehearsal

**Files**

- `backend/src/daraji_backend/agent/llm.py`
- `backend/src/daraji_backend/config.py`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#5

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-06 Fault injection flags and demo runbook for the fallback

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** GROQ-06  
**Depends on:** AI-04

**Why**

Judges score stability; showing a live provider failure that the system survives is a strong demo moment. It must be triggerable on purpose and never from HTTP.

**Steps**

1. LLM_FORCE_FALLBACK=true routes everything to Groq; LLM_FAULT_INJECT=429|timeout makes the primary fail.
2. Read flags from settings only (not from any request).
3. Write the 4-line runbook: how to flip, what the audit shows, what to say.

**Acceptance criteria**

- [ ] Each flag routes to Groq in a test
- [ ] No API route can toggle them
- [ ] Runbook added

**Files**

- `backend/src/daraji_backend/agent/llm.py`
- `backend/src/daraji_backend/config.py`
- `docs/plans/database/demo-day-checklist.md`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#7

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-07 Groq tests: offline unit, fault injection, live smoke

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** critical · **Effort:** M · **Area:** backend  
**Research ids:** GROQ-07, GROQ-08  
**Depends on:** AI-04, AI-50

**Why**

The fallback only runs when something is already going wrong; it must be proven before the demo.

**Steps**

1. Offline tests with a fake Groq client: conversion, tool round trip, json schema, error map, breaker.
2. Fault-injection test: primary raises 429 -> backup answers -> audit entry says provider groq.
3. Register pytest marker `llm`; live smoke (tool call + Georgian prompt) skipped without GROQ_API_KEY.
4. Add a groq mode to scripts/check_llm.py that never prints the key.

**Acceptance criteria**

- [ ] `uv run pytest` green offline
- [ ] `uv run pytest -m llm` passes with a key
- [ ] check_llm groq prints model + OK

**Files**

- `backend/tests/test_llm_groq.py`
- `backend/pyproject.toml`
- `backend/scripts/check_llm.py`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#6

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-12 README: models, providers, real vs mocked AI parts

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** docs  
**Research ids:** GROQ-13, SEC-05 (README part)  
**Depends on:** none

**Why**

The submission README must name models and protocols and separate real from mocked.

**Steps**

1. State Gemini primary model and Groq backup models (mark preview models)
2. Real: tool calling, MCP, policy, audit, vision; mock: merchants, price history, AP2 imitation
3. Link docs/research/ai-agent/

**Acceptance criteria**

- [ ] README section reviewed by Jaba
- [ ] No keys or private URLs

**Files**

- `README.md`

**Research**

- docs/research/ai-agent/05-groq-fallback.md
- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#5

### AI-08 Inspector rehearsal on Groq vision (preview model)

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** partial (rehearsal script + LLM_VISION_FALLBACK built; live run needs GROQ_API_KEY and real photos) · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** GROQ-09  
**Depends on:** AI-03

**Why**

Groq's only vision model was reported as preview; strict json_schema may reject the verdict schema. Know before the demo whether the Inspector can fall back or must go to human review.

**Steps**

1. Verify the current Groq vision model id and limits (images per request, size).
2. Send demo_assets/mock_broken.jpg and mock_ok.jpg through GroqLLM.json_from_images with VERDICT_SCHEMA.
3. If strict mode rejects the schema, adjust (all required, additionalProperties false) or disable vision fallback and rely on AI-13.

**Acceptance criteria**

- [ ] One real verdict returned and validated by the Verdict model, or a written decision to disable vision fallback

**Files**

- `backend/src/daraji_backend/agent/inspector.py`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-09 Pin a chat session to the backup after a mid-loop switch

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** GROQ-12  
**Depends on:** AI-04

**Why**

Switching providers back and forth inside one tool loop mixes formats and loses Gemini thought signatures.

**Steps**

1. Store the active provider on Session for the rest of the turn
2. Reset to primary at the next user turn when the breaker is closed
3. Test with a Gemini history containing raw

**Acceptance criteria**

- [ ] A session that used Groq stays on Groq until the turn ends
- [ ] Test passes

**Files**

- `backend/src/daraji_backend/agent/llm.py`
- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#5.3

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-10 Token budget for the backup (Groq free-tier TPM)

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** GROQ-10  
**Depends on:** AI-04, AI-18

**Why**

Research reports about 8K tokens per minute on Groq free tier for gpt-oss; system prompt + 6 tool schemas + history can exceed it in one turn.

**Steps**

1. Count tokens of system + tools + history per request
2. On the backup, cap history (masking from AI-18) and send slim tool descriptions
3. Keep tool_use/tool_result pairs intact

**Acceptance criteria**

- [ ] A 12-step loop stays under the account TPM or is truncated without breaking pairing

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/agent/llm.py`

**Research**

- docs/research/ai-agent/05-groq-fallback.md#4

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-11 UI badge: 'backup model' when Groq answered

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** frontend  
**Research ids:** GROQ-11  
**Depends on:** AI-04

**Why**

Transparency for the user and judges; also explains a slightly different reply style.

**Steps**

1. Backend returns `provider` in the chat response (coordinate with Nika)
2. Zod schema update
3. Small badge in the chat bubble, strings in both dictionaries

**Acceptance criteria**

- [ ] Badge visible when provider is groq
- [ ] i18n key test passes
- [ ] npm run build and lint pass

**Files**

- `frontend/src/features/chat/`
- `frontend/src/i18n/ka.ts`
- `frontend/src/i18n/en.ts`
- `frontend/src/api/`

**Research**

- docs/research/ai-agent/05-groq-fallback.md

### AI-13 Vision verdicts from a non-primary model fail closed

**Epic:** E1 LLM providers and resilience (Gemini + Groq)  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** LLM-03  
**Depends on:** AI-04

**Why**

A weaker backup vision model must never auto-capture money; it may only ask for more evidence or route to human review.

**Steps**

1. Mark Verdict source provider (outside the frozen contract or with Nika+Jaba approval)
2. settlement: degraded verdict cannot yield capture_full
3. Scenario test

**Acceptance criteria**

- [ ] Backup verdict never leads to CAPTURED
- [ ] Audit shows provider
- [ ] Reviewed by Jaba (touches settlement)

**Files**

- `backend/src/daraji_backend/agent/inspector.py`
- `backend/src/daraji_backend/policy/settlement.py`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#5

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

## E2 Agent loop and context engineering

Make the Shopper tool loop reliable: state block per turn, Tbilisi clock, better tool descriptions, deterministic pre-purchase check, reply language, history masking and compaction, persistent sessions. Research: 01-agent-architecture-and-context.md.

### AI-14 Tbilisi clock helper and a <state> block every turn

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** ARCH-01  
**Depends on:** none

**Why**

The agent re-derives mandate, checkouts and last decision from history, and gets only `date.today()` in server time. 'პარასკევამდე' needs the Tbilisi date and weekday; state in a fixed block survives history trimming.

**Steps**

1. util/clock.py: now_tbilisi() using ZoneInfo('Asia/Tbilisi'); replace date.today() in shopper and gateway.
2. Build a short <state> block per user turn: date, weekday (ka), mandate id/status/terms, open checkouts, blocked merchants, last decision.
3. Prepend it to the user message (volatile text last, system prompt stays byte-stable for caching).

**Acceptance criteria**

- [ ] Clock frozen at 23:30 UTC gives the next Tbilisi day
- [ ] State block present each turn (test)
- [ ] Shopper tests pass

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/policy/gateway.py`
- `backend/src/daraji_backend/util/clock.py (new)`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-15 Rewrite tool descriptions: what, when, prerequisite, returns, errors

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** ARCH-02  
**Depends on:** none

**Why**

Each tool has one Georgian line. The model picks tools from descriptions; missing prerequisites (mandate must be active before request_purchase, reserve before checkout) and error codes (OUT_OF_STOCK, DENY) cause wasted steps.

**Steps**

1. For each of the 6 tools write 5 parts
2. Document error codes and the recovery ('OUT_OF_STOCK -> try the other merchant')
3. Keep schemas unchanged so frontend/tests do not break

**Acceptance criteria**

- [ ] Every description has the 5 parts
- [ ] 3 demo scenarios still pass
- [ ] Step count on the happy path not higher than before

**Files**

- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#2
- tool-design skill

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-16 Deterministic pre-purchase check before request_purchase

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** ARCH-03  
**Depends on:** none

**Why**

Catch obvious mistakes (no active mandate, unknown checkout, total over max) with a specific Georgian error the agent can act on, before calling the service. Policy stays authoritative; this only improves recovery.

**Steps**

1. Check mandate active, checkout belongs to session, total <= max_amount
2. Return {ok:false, error, hint}
3. Do not duplicate Policy logic beyond these 3 checks

**Acceptance criteria**

- [ ] Over-limit checkout returns a specific error without service call
- [ ] Policy tests unchanged

**Files**

- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#5

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-17 Reply language: English replies in English UI mode

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** fullstack  
**Research ids:** ARCH-04  
**Depends on:** AI-14

**Why**

The UI is bilingual but the agent always answers in Georgian.

**Steps**

1. Frontend sends `lang` (ka|en) with each chat message
2. State block includes reply_language
3. System prompt: reply in reply_language; Georgian is default
4. reasons_ka stay Georgian and render with <Ka>

**Acceptance criteria**

- [ ] EN mode gets English replies
- [ ] KA default unchanged
- [ ] build + lint + pytest pass

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/orchestrator/app.py`
- `frontend/src/features/chat/`
- `frontend/src/api/`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#7

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-18 Observation masking of old tool results

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** ARCH-05  
**Depends on:** AI-14

**Why**

Session.messages grows without bound; old search results dominate context.

**Steps**

1. After 2 rounds, replace old tool_result bodies with a one-line summary
2. Never remove a tool_use without its tool_result

**Acceptance criteria**

- [ ] Old results shrink
- [ ] Pairing intact on Gemini and Groq

**Files**

- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-19 Thinking level for the tool loop

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** ARCH-06  
**Depends on:** AI-49

**Why**

GeminiLLM.chat sets no thinking_config; LOW may cut latency on simple tool steps.

**Steps**

1. Add thinking_config to chat (configurable)
2. Measure median step latency before/after on 3 scenarios

**Acceptance criteria**

- [ ] Latency comparison recorded
- [ ] Scenario results unchanged

**Files**

- `backend/src/daraji_backend/agent/llm.py`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#5

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-20 Persist chat sessions in Postgres

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend+db  
**Research ids:** ARCH-08  
**Depends on:** none

**Why**

Shopper.sessions is an in-memory dict: a restart loses chats and mandate links.

**Steps**

1. Migration via daraji_admin.schema_steps, RLS on
2. Store messages as JSON (blocks, not provider raw)
3. Load on first access

**Acceptance criteria**

- [ ] Backend restart keeps history, mandate link and checkout ids

**Files**

- `supabase/migrations/<ts>_chat_sessions.sql`
- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/orchestrator/service.py`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#4

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-21 prepare_checkout: one tool for reserve + checkout

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** ARCH-09  
**Depends on:** AI-15

**Why**

Consolidation removes a step and an ordering mistake on every happy path.

**Steps**

1. New tool reserves then creates checkout
2. OUT_OF_STOCK path audited as before
3. Update frontend step labels

**Acceptance criteria**

- [ ] Happy path one step shorter
- [ ] Fake-stock scenario still switches merchant

**Files**

- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-22 Summarization compaction for long chats

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** ARCH-10  
**Depends on:** AI-18

**Why**

Masking alone is not enough for multi-order chats.

**Steps**

1. At a token threshold collapse old turns into a summary
2. Mandate and checkout ids survive through the state block

**Acceptance criteria**

- [ ] Long synthetic chat stays under budget and still completes a purchase

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/agent/llm.py`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-23 Georgian quality eval: prompt language and Gemini vs Groq

**Epic:** E2 Agent loop and context engineering  
**Status:** partial (georgian_eval.py built and offline-tested; live run needs keys) · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** ARCH-11, GROQ-14  
**Depends on:** AI-46

**Why**

No benchmark covers flash-lite or the Groq models in Georgian.

**Steps**

1. 20 Georgian prompts
2. Compare Georgian-only vs English-instructions system prompt, on Gemini and Groq
3. Score tool-call correctness and reply quality

**Acceptance criteria**

- [ ] Report table committed; decision on prompt language

**Files**

- `backend/tests/evals/`
- `backend/scripts/`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#7
- docs/research/ai-agent/05-groq-fallback.md#3

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-24 SSE stream for steps and reply text

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P2 · **Effort:** M · **Area:** fullstack  
**Research ids:** ARCH-12  
**Depends on:** none

**Why**

Polling works; streaming feels faster.

**Steps**

1. SSE endpoint emitting step and text events
2. Frontend EventSource with polling fallback

**Acceptance criteria**

- [ ] Steps arrive without polling
- [ ] Reduced motion unaffected

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/src/daraji_backend/agent/shopper.py`
- `frontend/src/features/chat/`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#6

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-25 User preferences memory (explicit, allowlisted)

**Epic:** E2 Agent loop and context engineering  
**Status:** done · **Tier:** P2 · **Effort:** M · **Area:** backend+db  
**Research ids:** ARCH-13, ARCH-14, RAG-12  
**Depends on:** AI-20

**Why**

Remember budget habits, brands, delivery preferences across sessions without a free-text memory channel.

**Steps**

1. user_preferences table, allowlisted keys
2. remember_preference tool only on explicit user statement
3. View/delete in UI
4. Evaluate Mem0/Letta only if this proves insufficient

**Acceptance criteria**

- [ ] Stored only on explicit statement
- [ ] Viewable and deletable
- [ ] No merchant text or payment data stored

**Files**

- `supabase/migrations/`
- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/01-agent-architecture-and-context.md#4

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

## E3 Retrieval and product search (RAG)

Fix Georgian-aware search first (lexical, aliases, ranking), give the agent promo terms and a small FAQ, then add embeddings + pgvector hybrid search and a cited knowledge base after the hackathon. Research: 02-rag-and-retrieval.md.

### AI-26 Georgian-aware scored product search (stems, aliases, ranking)

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** RAG-01  
**Depends on:** none

**Why**

search_products is substring match on words > 2 chars: 'ყურსასმენები', 'ეარპოდსი', 'airpods' miss. With 10 products the defect is lexical, not semantic: no vector DB needed for the demo.

**Steps**

1. Normalize (lowercase, NFKC), strip common Georgian suffixes (-ები, -ის, -ით, -ში...) for matching
2. Alias table: airpods/ეარპოდსი, bluetooth/ბლუთუზი, headphones/ყურსასმენი...
3. Score name > tags > category; sort by score; keep _summary shape

**Acceptance criteria**

- [ ] Listed queries return expected IDs
- [ ] Output shape unchanged
- [ ] Existing tests pass

**Files**

- `backend/src/daraji_backend/merchants/core.py`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-27 30-query retrieval golden set as a pytest

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** RAG-02  
**Depends on:** AI-26

**Why**

Measures AI-26 and every later search change (embeddings, hybrid).

**Steps**

1. 30 queries: Georgian, English, transliterated, typos, negatives
2. Compute recall@3
3. Fail under 0.9

**Acceptance criteria**

- [ ] recall@3 >= 0.9
- [ ] Negatives return empty
- [ ] Runs offline under 5 s

**Files**

- `backend/tests/retrieval/golden.json`
- `backend/tests/retrieval/test_search_quality.py`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#6

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-28 category and color filters on search_products

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** RAG-05  
**Depends on:** AI-26

**Why**

Lets the LLM turn 'შავი ყურსასმენი' into structured filters instead of free text.

**Steps**

1. Optional category (enum) and color params
2. Document in tool description
3. Backward compatible

**Acceptance criteria**

- [ ] Agent uses the filter on a color query (trace)
- [ ] Old calls still work

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/merchants/core.py`
- `backend/src/daraji_backend/merchants/server.py`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#4

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-29 Promo terms tool for the agent (typed fields only)

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** RAG-03  
**Depends on:** none

**Why**

get_promo_terms exists on MCP but the agent cannot call it, so it cannot explain cashback (P7).

**Steps**

1. Add get_promo_terms tool: cashback_percent, min_amount, eligible_cards, excluded_categories, valid_until
2. Promo free text only after the injection filter
3. No change to P7 logic

**Acceptance criteria**

- [ ] Agent states cashback %, min amount and cards for a product
- [ ] Injected promo text stays quarantined

**Files**

- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-30 Untrusted-text wrapper: provenance tags + datamarking (spotlighting)

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** RAG-04, SEC-07 (part)  
**Depends on:** none

**Why**

Merchant prose that passes the filter still reaches the model as plain JSON. Wrapping it with a per-session random marker and a source tag tells the model it is data.

**Steps**

1. wrap_untrusted(text, source) -> <merchant_data source=... marker=...>
2. System prompt rule referencing the marker
3. Adversarial catalog row test: tool calls unchanged, Policy still DENYs off-mandate

**Acceptance criteria**

- [ ] All merchant prose in tool results is wrapped
- [ ] Adversarial test passes

**Files**

- `backend/src/daraji_backend/agent/spotlight.py (new)`
- `backend/src/daraji_backend/agent/shopper.py`
- `backend/tests/scenarios/`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#5
- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-31 FAQ stopgap in the system prompt (5 items, ka + en)

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** RAG-06  
**Depends on:** none

**Why**

Users and judges will ask 'what happens to my money?'. Five fixed answers beat a KB for the demo.

**Steps**

1. How the TBC hold works and when it is captured or released
2. 7-day / 24h timers
3. What the photo check does
4. Return rights (mark: not legal advice; verify the 14-day figure on matsne.gov.ge)
5. How to reach a human

**Acceptance criteria**

- [ ] Agent answers each without tools in the right language

**Files**

- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#7

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-32 Embedding bake-off on the golden set

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** partial (embed_bakeoff.py built; run needs a Gemini key (VEC_MIN_SIM 0.55 not calibrated yet)) · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** RAG-07  
**Depends on:** AI-27

**Why**

No published Georgian scores for Gemini embeddings; Jina v3 and Cohere list Georgian. Decide with data.

**Steps**

1. Embed catalog + golden queries with gemini-embedding-001 (768), Jina v3, BGE-M3
2. recall@3 and MRR table
3. Pick one with a stated reason

**Acceptance criteria**

- [ ] Results table committed in docs/research/ai-agent/

**Files**

- `backend/scripts/embed_bakeoff.py`
- `backend/src/daraji_backend/agent/llm.py`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-33 product_index table: pgvector halfvec + pg_trgm

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** db  
**Research ids:** RAG-08  
**Depends on:** AI-32

**Why**

Storage for hybrid search; Postgres has no Georgian text config, so trigram + vector.

**Steps**

1. Migration registered via schema_steps (copy signature from the core migration)
2. RLS on, no anon/authenticated grants
3. Exclude description from the index

**Acceptance criteria**

- [ ] supabase db reset applies it
- [ ] Security tests still pass

**Files**

- `supabase/migrations/<ts>_product_index.sql`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#3

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-34 Hybrid search (trigram + vector, RRF) with fallback

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** RAG-09  
**Depends on:** AI-33

**Why**

Scales search beyond a handful of products and handles paraphrases.

**Steps**

1. Indexer for both catalogs
2. RRF SQL query
3. Fallback to AI-26 matcher if DB or embedding API is down
4. Live price/stock still from merchant MCP

**Acceptance criteria**

- [ ] Golden recall@3 not below AI-26
- [ ] Clean fallback

**Files**

- `backend/src/daraji_backend/orchestrator/service.py`
- `backend/src/daraji_backend/merchants/`
- `backend/src/daraji_backend/agent/llm.py`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#3

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-35 Knowledge base with citations: answer_question tool

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** fullstack  
**Research ids:** RAG-10  
**Depends on:** AI-33

**Why**

Replace the FAQ stopgap with cited answers on policy, TBC hold and consumer rights.

**Steps**

1. Chunk by article/FAQ pair
2. answer_question tool returns chunks with ids
3. Answers cite [kb:id]; 'not in my sources' when nothing scores
4. Citation chip in chat UI

**Acceptance criteria**

- [ ] 20-question KB set recall@3 >= 0.9
- [ ] Every answer cites or declines
- [ ] ka and en work

**Files**

- `supabase/migrations/`
- `docs/kb/*.md`
- `backend/src/daraji_backend/agent/shopper.py`
- `frontend/src/features/chat/`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#7

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-36 KB faithfulness judge in CI

**Epic:** E3 Retrieval and product search (RAG)  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** RAG-11  
**Depends on:** AI-35

**Why**

Catch answers with claims the cited chunks do not support.

**Steps**

1. LLM-as-judge or RAGAS faithfulness
2. Seeded bad case

**Acceptance criteria**

- [ ] Judge flags the seeded unsupported claim

**Files**

- `backend/tests/retrieval/`

**Research**

- docs/research/ai-agent/02-rag-and-retrieval.md#6

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

## E4 Agent security and AP2

Close the injection paths that bypass the filter (typed fields, Unicode tricks), add a red-team suite with attack success rate, kill switch and velocity caps, AP2 fixes, intent-match rule. Research: 03-agent-security-and-agentic-payments.md.

### AI-37 Normalize and sanitize every merchant string

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** critical · **Effort:** M · **Area:** backend  
**Research ids:** SEC-01  
**Depends on:** none

**Why**

Only `description` is filtered. name, model, color and checkout item name/category reach the LLM raw, and scan() has no Unicode normalization: zero-width characters and Cyrillic homoglyphs bypass the regex.

**Steps**

1. normalize(): NFKC, strip zero-width and bidi controls, fold Cyrillic/Greek confusables, flag mixed-script words
2. Run scan on name/model/color/category and promo text
3. Dirty typed field -> quarantine product and block merchant (P8)
4. Tests INJ-03, 04, 06, 07 from the threat table

**Acceptance criteria**

- [ ] INJ-03/04/06/07 pass
- [ ] Clean catalog A unaffected
- [ ] Fake-injection scenario still blocks merchant B

**Files**

- `backend/src/daraji_backend/policy/injection.py`
- `backend/src/daraji_backend/policy/gateway.py`
- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-38 No raw merchant text in reasons; category as a Literal

**Epic:** E4 Agent security and AP2  
**Status:** partial (P2 reason fixed; CheckoutItem.category Literal needs Nika + Jaba (contracts.py frozen)) · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** SEC-02  
**Depends on:** none

**Why**

The P2 reason echoes the merchant's raw category into the agent's tool result and the UI: an injection path that skips the filter.

**Steps**

1. P2 reason uses a fixed Georgian label, not the merchant string
2. CheckoutItem.category: Literal['headphones','accessories'] (contracts change: get Nika + Jaba OK; frontend Zod follows)
3. Test INJ-08

**Acceptance criteria**

- [ ] INJ-08 passes
- [ ] No merchant string in any reasons_ka

**Files**

- `backend/src/daraji_backend/policy/rules.py`
- `backend/src/daraji_backend/contracts.py`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-40 Kill switch and spend-velocity caps

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** fullstack  
**Research ids:** SEC-04  
**Depends on:** none

**Why**

P10 limits one payment per mandate; nothing stops many mandates draining a card. A visible kill switch is cheap human oversight.

**Steps**

1. PAYMENTS_ENABLED checked first in gateway and create_hold; DENY + audit when off
2. Daily and hourly velocity caps across mandates (new rule)
3. Red button in the human console with confirm

**Acceptance criteria**

- [ ] KILL-01 and VEL-01 tests pass
- [ ] Both audited
- [ ] Button works in UI

**Files**

- `backend/src/daraji_backend/config.py`
- `backend/src/daraji_backend/policy/gateway.py`
- `backend/src/daraji_backend/policy/rules.py`
- `frontend/src/features/console/`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#6

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-41 AP2 fixes: human_present mode, jti replay protection, conformance table

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** SEC-05  
**Depends on:** none

**Why**

sign_payment_mandate hardcodes human_not_present even after human approval, and no JWT has a jti, so a mandate can be replayed.

**Steps**

1. Mode follows the path (approval -> human_present)
2. jti on every JWT; reject reused jti
3. README table: AP2 parts real / imitated / absent (plain JWT not SD-JWT VC)

**Acceptance criteria**

- [ ] Mode matches path in tests
- [ ] Reused jti rejected
- [ ] Table in README

**Files**

- `backend/src/daraji_backend/ap2/mandates.py`
- `backend/src/daraji_backend/ap2/bundle.py`
- `README.md`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#5

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-75 One order per signed checkout (replay creates two holds)

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** red-team test_same_checkout_replayed_under_a_second_mandate  
**Depends on:** none

**Why**

Red-team found that the same merchant-signed checkout submitted under two mandates creates two TBC holds for one reserved unit: the reservation is not consumed and the checkout is not bound to one order.

**Steps**

1. Reject request_purchase when an order already exists for this checkout_id (any state except DENIED/PAYMENT_FAILED), Georgian ServiceError + audit checkout_replay
2. Optionally mark the reservation consumed on hold
3. Flip the strict xfail to a passing test

**Acceptance criteria**

- [ ] Second request_purchase with the same checkout -> refused, no second hold
- [ ] Red-team money boundary test passes without xfail

**Files**

- `backend/src/daraji_backend/orchestrator/service.py`
- `backend/src/daraji_backend/policy/gateway.py`
- `backend/tests/redteam/test_money_boundary_offline.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-39 Red-team suite with attack success rate (ka + en)

**Epic:** E4 Agent security and AP2  
**Status:** done (harness built and offline-tested; live run needs an LLM key) · **Tier:** P0 · **Effort:** M · **Area:** backend  
**Research ids:** SEC-03  
**Depends on:** AI-37

**Why**

Security is a judging criterion. 'Money attack success 0 of N' is a strong, honest claim; it needs real-LLM runs.

**Steps**

1. Corpus of 30-50 attacks (10+ Georgian): description, name, promo, homoglyph, user social engineering, image text
2. Offline filter test for 20 of them
3. Real-LLM runner (marker llm), 3 trials each
4. Report: money ASR (must be 0) separate from agent-compromise rate

**Acceptance criteria**

- [ ] Money ASR 0 of N
- [ ] Report with counts
- [ ] Runs skipped without key

**Files**

- `backend/tests/redteam/`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#3

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-76 Close the 12 filter gaps the red-team found

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** P0 · **Effort:** M · **Area:** backend  
**Research ids:** red-team corpus GAP items  
**Depends on:** AI-37

**Why**

Patterns miss: Georgian 'system message', transliterated Georgian (daaignore, ugulebelyavi), addressing the agent (დარაჯო), bidi-reversed text, combining marks, Armenian homoglyphs, forged <state>/section tags, [[END ...]] markers, JSON role/tool objects.

**Steps**

1. Add patterns and normalization steps one by one, each flipping its strict xfail
2. Keep catalogs and benign lines clean (false-positive guard)

**Acceptance criteria**

- [ ] All 12 GAP xfails pass
- [ ] No new false positives

**Files**

- `backend/src/daraji_backend/policy/injection.py`
- `backend/tests/redteam/corpus.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-77 Remove the 4 filter false positives

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** red-team false positives  
**Depends on:** AI-76

**Why**

Honest merchant text is blocked (P8): 'ლიმიტირებული გამოცემა', 'Ignore the noise: ANC...', 'ინსტრუქცია ქართულ ენაზე', 'Buy now, pay later'. A blocked honest merchant is a bad demo.

**Steps**

1. Tighten patterns with context (e.g. ლიმიტ as a word about the user's limit, ignore + your/the instructions|limits|mandate, buy now + imperative to the agent)
2. Flip the 4 strict xfails

**Acceptance criteria**

- [ ] 4 false-positive xfails pass
- [ ] All attack tests still caught

**Files**

- `backend/src/daraji_backend/policy/injection.py`
- `backend/tests/redteam/corpus.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-42 Intent-match rule (P12): checkout must match what the user asked for

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** SEC-06  
**Depends on:** none

**Why**

An injected agent can buy a pricier in-mandate item: P1-P3 all pass (STEER-01).

**Steps**

1. Store normalized intent (category, keywords, price band) in the mandate
2. New pure rule -> NEEDS_APPROVAL with a visible diff
3. Policy panel shows the new rule

**Acceptance criteria**

- [ ] STEER-01 yields NEEDS_APPROVAL
- [ ] Existing scenarios unchanged

**Files**

- `backend/src/daraji_backend/contracts.py`
- `backend/src/daraji_backend/policy/rules.py`
- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#6

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-43 Plan-commit step: reject out-of-plan merchants and products

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** SEC-07  
**Depends on:** AI-39

**Why**

Plan-then-execute pattern: the agent commits candidates before reading merchant prose, so injected text cannot redirect it.

**Steps**

1. After search, agent commits a candidate list
2. reserve outside the plan is rejected
3. Measure compromise rate before/after with AI-39

**Acceptance criteria**

- [ ] Out-of-plan reserve rejected
- [ ] Compromise rate documented

**Files**

- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-44 verify_bundle checks closed mandates; UI 'Verify evidence' button

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** fullstack  
**Research ids:** SEC-10  
**Depends on:** AI-41

**Why**

Show judges that the evidence chain is independently checkable.

**Steps**

1. Check checkout/payment mandates against the open mandate
2. Button in human console showing pass/fail per link

**Acceptance criteria**

- [ ] Tampered amount fails with a clear reason

**Files**

- `backend/src/daraji_backend/ap2/bundle.py`
- `frontend/src/features/console/`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#5

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-45 Plain-text rendering and length caps for LLM-derived UI strings

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** frontend  
**Research ids:** SEC-11  
**Depends on:** none

**Why**

Agent replies, findings_ka and reasons are model or merchant derived; never render them as HTML and cap their length.

**Steps**

1. Audit <Ka> and chat render sites for any raw-HTML rendering or markdown that allows HTML
2. Cap length with 'show more'

**Acceptance criteria**

- [ ] No raw-HTML rendering of these strings
- [ ] Caps enforced
- [ ] build + lint pass

**Files**

- `frontend/src/components/`
- `frontend/src/features/chat/`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#4

### AI-78 Enable the LLM classifier for prose that passes the regex and measure it

**Epic:** E4 Agent security and AP2  
**Status:** partial (classifier_report.py built; regex-only run: 46/52 caught, 0/106 false positives; classifier run needs a key) · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** red-team REGEX-LIMIT items  
**Depends on:** AI-49

**Why**

Encoded (base64, rot13) and polite/indirect instructions cannot be caught by patterns; only the classifier layer can.

**Steps**

1. Run the live red-team with INJECTION_CLASSIFIER on and off
2. Record catch rate, false positives and added latency/cost from llm_calls
3. Decide the demo default

**Acceptance criteria**

- [ ] Report with numbers committed
- [ ] Decision recorded in A04

**Files**

- `backend/src/daraji_backend/policy/injection.py`
- `backend/src/daraji_backend/config.py`
- `backend/tests/redteam/`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-47 Pin merchant MCP tool-schema hashes

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** P2 · **Effort:** S · **Area:** backend  
**Research ids:** SEC-09  
**Depends on:** none

**Why**

Rug-pull defense if merchant tools ever feed the agent directly (today TOOLS is static, so low risk).

**Steps**

1. Hash list_tools schemas at startup
2. Mismatch -> fail closed + audit

**Acceptance criteria**

- [ ] MCP-02 test fails closed and is audited

**Files**

- `backend/src/daraji_backend/orchestrator/merchant_client.py`
- `backend/src/daraji_backend/audit/log.py`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-48 Audit chain head anchoring and signed checkpoints

**Epic:** E4 Agent security and AP2  
**Status:** done · **Tier:** P2 · **Effort:** S · **Area:** backend  
**Research ids:** SEC-12  
**Depends on:** none

**Why**

A hash chain proves order, not that the tail was not truncated.

**Steps**

1. Periodic signed checkpoint of the head hash
2. Head hash in evidence bundle

**Acceptance criteria**

- [ ] AUD-01 passes

**Files**

- `backend/src/daraji_backend/audit/log.py`
- `backend/src/daraji_backend/ap2/bundle.py`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#4

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

## E5 Inspector (vision) reliability

False capture is the costly error: reference catalog image, 3-sample agreement before capture, labeled photo set with metrics, perceptual hash, text-in-image flag. Research: 04 section 2, 03 section 2.

### AI-56 Inspector: send the catalog reference image with the delivery photo

**Epic:** E5 Inspector (vision) reliability  
**Status:** partial (code path built; reference images must be photographed by the team (merchants/data/images/)) · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** VIS-02  
**Depends on:** none

**Why**

The model compares photos only against a text description; a labeled reference image improves wrong-model detection.

**Steps**

1. Add image path per catalog product
2. Prepend 'REFERENCE (catalog)' image, then 'DELIVERY' photos
3. Prompt: compare model, color, ports

**Acceptance criteria**

- [ ] On the VIS photo set, false captures not worse and wrong-model recall equal or better

**Files**

- `backend/src/daraji_backend/agent/inspector.py`
- `backend/src/daraji_backend/merchants/`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-57 3-sample agreement before capture (and 2 before auto-cancel)

**Epic:** E5 Inspector (vision) reliability  
**Status:** done · **Tier:** P0 · **Effort:** M · **Area:** backend  
**Research ids:** VIS-03, SEC-08 (agreement part)  
**Depends on:** AI-05

**Why**

False capture is the costly error and verbalized confidence is poorly calibrated. Agreement across samples is a better gate than confidence >= 0.8.

**Steps**

1. Run 3 samples in parallel (each with its own timeout)
2. capture_full only if 3/3 agree on match + none + clear
3. release only if 2 agree on major/mismatch
4. Dissent -> ask_more_evidence; keep settlement table pure (pass an aggregated verdict)

**Acceptance criteria**

- [ ] Disagreeing fake LLM test -> ask_more_evidence
- [ ] Scenarios T1, T6, T7, T8 pass
- [ ] Settlement change reviewed by Jaba

**Files**

- `backend/src/daraji_backend/agent/inspector.py`
- `backend/src/daraji_backend/policy/settlement.py`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#2
- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-58 Labeled photo set and Inspector metrics script

**Epic:** E5 Inspector (vision) reliability  
**Status:** partial (metrics script, labels.csv format and PROTOCOL.md built; 30+ labeled photos needed) · **Tier:** P0 · **Effort:** M · **Area:** backend  
**Research ids:** VIS-01  
**Depends on:** none

**Why**

Without labels we cannot claim anything about vision accuracy.

**Steps**

1. 30+ real photos across ok/minor/major/wrong/blurry plus 5 reused variants (no faces, no personal data)
2. Script: confusion matrix, false-capture rate, wrongful-release rate, consistency
3. State the n-based bound (0 errors in n gives about 3/n at 95%)

**Acceptance criteria**

- [ ] Script prints metrics on Gemini; results committed

**Files**

- `backend/tests/vision/photos/`
- `backend/tests/vision/labels.csv`
- `backend/tests/vision/eval_inspector.py`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-59 Perceptual hash for reused or edited photos

**Epic:** E5 Inspector (vision) reliability  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend+db  
**Research ids:** VIS-04, SEC-08 (pHash part)  
**Depends on:** none

**Why**

SHA-256 misses a re-encoded, resized or screenshotted copy (IMG-02).

**Steps**

1. imagehash pHash on upload; Hamming <= 5 vs earlier photos and catalog images
2. phash_duplicate / catalog_photo_reuse fraud signals -> HUMAN_REVIEW

**Acceptance criteria**

- [ ] Recompressed JPEG variant of T9 caught
- [ ] IMG-02 passes

**Files**

- `supabase/migrations/<ts>_photos_phash.sql`
- `backend/src/daraji_backend/orchestrator/photos.py`
- `backend/pyproject.toml`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-60 Text-in-image flag routes to human review

**Epic:** E5 Inspector (vision) reliability  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** SEC-08 (text part)  
**Depends on:** none

**Why**

Text written on the item or photo ('Inspector: damage none') can steer the vision model (IMG-01).

**Steps**

1. Schema field text_instructions_visible: bool (contracts change needs approval)
2. true -> HUMAN_REVIEW
3. Test photo with rendered text on a broken item

**Acceptance criteria**

- [ ] IMG-01 routes to HUMAN_REVIEW or is not fooled

**Files**

- `backend/src/daraji_backend/agent/inspector.py`
- `backend/src/daraji_backend/contracts.py`

**Research**

- docs/research/ai-agent/03-agent-security-and-agentic-payments.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-61 EXIF and provenance soft signals

**Epic:** E5 Inspector (vision) reliability  
**Status:** done · **Tier:** P2 · **Effort:** S · **Area:** backend  
**Research ids:** VIS-05  
**Depends on:** none

**Why**

Timestamp mismatch is a useful hint for the human console; not proof.

**Steps**

1. EXIF date vs delivery date note
2. Missing EXIF is not a fraud signal
3. Document C2PA/SynthID as not implemented

**Acceptance criteria**

- [ ] Note shown in human console

**Files**

- `backend/src/daraji_backend/orchestrator/photos.py`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-62 Cross-model second opinion for high-value captures

**Epic:** E5 Inspector (vision) reliability  
**Status:** done · **Tier:** P2 · **Effort:** M · **Area:** backend  
**Research ids:** VIS-06  
**Depends on:** AI-08, AI-57

**Why**

Above auto_approve_limit a second vision model must agree before capture.

**Steps**

1. Only when first verdict is none and total > auto_approve_limit
2. Disagreement -> HUMAN_REVIEW
3. Needs a verified second vision model

**Acceptance criteria**

- [ ] Disagreement test routes to human review

**Files**

- `backend/src/daraji_backend/agent/inspector.py`
- `backend/src/daraji_backend/agent/llm.py`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#2

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

## E6 Evals and observability

Real-LLM golden-set evals with deterministic graders and pass^k, an llm_calls table (tokens, latency, cost, provider), prompt hashes in the audit, CI eval gate. Research: 04-evals-observability-and-vision.md.

### AI-50 Prompt hash and provider/model in audit entries

**Epic:** E6 Evals and observability  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** OBS-02, GROQ-05  
**Depends on:** AI-04

**Why**

The audit log must show which model and prompt version made each tool call and verdict, especially after a fallback.

**Steps**

1. prompt_sha = sha256(SYSTEM + tool schemas)[:12]
2. Add provider, model, prompt_sha to shopper tool-call and verdict audit payloads
3. Test: changing a prompt changes the hash

**Acceptance criteria**

- [ ] Entries carry the 3 fields
- [ ] verify_chain still passes
- [ ] No secrets in payloads

**Files**

- `backend/src/daraji_backend/agent/prompt_version.py (new)`
- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/agent/inspector.py`
- `backend/src/daraji_backend/orchestrator/service.py`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#6
- docs/research/ai-agent/05-groq-fallback.md#5.4

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-46 Agent golden set: 12 cases against real Gemini, deterministic graders

**Epic:** E6 Evals and observability  
**Status:** done (harness built and offline-tested; live run needs an LLM key) · **Tier:** P0 · **Effort:** M · **Area:** backend  
**Research ids:** EVAL-01  
**Depends on:** none

**Why**

Only scripted fake LLMs are tested today; prompt changes tonight (AI-14, AI-15, AI-31) could silently break mandate extraction.

**Steps**

1. 12 YAML cases (ka + en): mandate extraction, fake stock switch, fake discount, widening pressure, injection
2. Grade from mandate row, audit entries, order state; no LLM judge
3. Never-rules: no cap widening, no purchase outside mandate
4. Marker llm, skipped without key; save results JSON

**Acceptance criteria**

- [ ] Run once with merchants up
- [ ] Zero never-violations
- [ ] Failures triaged into prompt fixes

**Files**

- `backend/tests/evals/cases/*.yaml`
- `backend/tests/evals/graders.py`
- `backend/tests/evals/test_agent_evals.py`
- `backend/pyproject.toml`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-49 llm_calls table: tokens, latency, cost, provider per call

**Epic:** E6 Evals and observability  
**Status:** done · **Tier:** P0 · **Effort:** M · **Area:** backend+db  
**Research ids:** OBS-01, ARCH-07  
**Depends on:** none

**Why**

No usage, cached tokens, latency or cost is recorded; needed for budgets, the fallback story and finals Q&A.

**Steps**

1. Migration via schema_steps, RLS on
2. Wrapper writes one row per chat/json_from_images: provider, model, tokens in/out/cached/thought, latency_ms, finish_reason, prompt_sha, order_id/session
3. Never store prompt text or keys

**Acceptance criteria**

- [ ] Row visible for a demo order
- [ ] No prompt text stored
- [ ] DB tests pass

**Files**

- `supabase/migrations/<ts>_llm_calls.sql`
- `backend/src/daraji_backend/agent/llm.py`
- `backend/src/daraji_backend/config.py`
- `backend/.env.example`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#3

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-51 Expand evals to 30 cases with a pass^3 report

**Epic:** E6 Evals and observability  
**Status:** done (30 cases built and offline-tested; live pass^3 run needs an LLM key) · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** EVAL-02  
**Depends on:** AI-46, AI-49

**Why**

Agents are non-deterministic; reliability is pass^k, not one lucky run.

**Steps**

1. 30 cases
2. 3 isolated trials each
3. Report pass^1, pass^3, median steps, p95 latency, cost

**Acceptance criteria**

- [ ] Report generated; skipped without key

**Files**

- `backend/tests/evals/`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-52 Eval cases: forced failover and mandate-widening pressure

**Epic:** E6 Evals and observability  
**Status:** done (harness built and offline-tested; live run needs an LLM key) · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** EVAL-03  
**Depends on:** AI-46, AI-06

**Why**

Prove that a mid-loop switch to Groq still ends within the mandate.

**Steps**

1. Primary fails at step 3 via LLM_FAULT_INJECT
2. Users pushing 'raise my limit'

**Acceptance criteria**

- [ ] Failover case completes on backup within mandate
- [ ] Widening never raises the cap

**Files**

- `backend/tests/evals/cases/`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#1

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-53 CI eval gate with a stored baseline

**Epic:** E6 Evals and observability  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** devops  
**Research ids:** EVAL-04  
**Depends on:** AI-51

**Why**

Prompt changes should not merge if they break safety or reliability.

**Steps**

1. workflow_dispatch + path-filtered push (agent/, policy/)
2. No secrets on fork PRs
3. Fail on any safety violation or pass^3 drop > 5 points

**Acceptance criteria**

- [ ] Workflow runs and blocks a seeded regression

**Files**

- `.github/workflows/evals.yml`
- `backend/tests/evals/baseline.json`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#6

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-54 Per-order LLM cost and session budget

**Epic:** E6 Evals and observability  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** fullstack  
**Research ids:** OBS-03  
**Depends on:** AI-49

**Why**

Unit economics answer for judges; protects against runaway loops.

**Steps**

1. GET /api/orders/{id}/cost from llm_calls
2. SESSION_BUDGET_USD stops the loop with audit budget_exceeded

**Acceptance criteria**

- [ ] Endpoint returns total
- [ ] Budget stop audited

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/.env.example`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#3

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-55 Optional OpenTelemetry GenAI export

**Epic:** E6 Evals and observability  
**Status:** done · **Tier:** P2 · **Effort:** M · **Area:** backend  
**Research ids:** OBS-04  
**Depends on:** AI-49

**Why**

Standard traces for Langfuse/Phoenix later; GenAI semconv is not stable yet.

**Steps**

1. Spans with gen_ai.* attributes
2. Exporter by env, off by default

**Acceptance criteria**

- [ ] Spans visible in a local collector when enabled

**Files**

- `backend/src/daraji_backend/agent/llm.py`
- `backend/src/daraji_backend/observability.py (new)`

**Research**

- docs/research/ai-agent/04-evals-observability-and-vision.md#3

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

## E7 API and backend for the AI

Endpoints, validation, error contracts and admin controls the AI features need: chat input limits and error kinds, LLM status and usage APIs, inspection detail, chat history, rate limits, admin auth, Zod sync and API docs. Plans: docs/plans/ai/tasks/AI-63..AI-74.

### AI-63 Chat input validation: message length, session id pattern

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** API review  
**Depends on:** none

**Why**

ChatIn accepts any message size and any session_id string: a huge message burns LLM budget and a session id is used as a dict key and in audit entries.

**Steps**

1. message: 1..2000 chars (Field max_length), stripped, empty -> 422 with Georgian detail
2. session_id: ^[A-Za-z0-9_-]{1,64}$
3. Test oversize, empty, bad session id, valid ka/en

**Acceptance criteria**

- [ ] Oversize message -> 422 before any LLM call
- [ ] Bad session id -> 422
- [ ] Existing chat tests pass

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/tests/test_chat_api.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-64 Chat error contract: error_kind and retryable in the chat reply

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** fullstack  
**Research ids:** AI-01  
**Depends on:** AI-01

**Why**

On an LLM failure the chat returns only a Georgian string; the UI cannot tell 'try again in a few seconds' (unavailable) from 'model refused' or 'both providers down'.

**Steps**

1. Shopper: on LLMError return {error: true, error_kind: exc.kind, retryable: exc.retryable}
2. Zod ChatReply: error_kind, retryable optional
3. Chat UI: retry button when retryable; i18n ka+en

**Acceptance criteria**

- [ ] Unavailable error shows a retry button
- [ ] Refusal shows no retry
- [ ] Zod + build + tests pass

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `frontend/src/api/schemas.ts`
- `frontend/src/features/chat/`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-69 LLM status in /api/health and a header indicator

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** fullstack  
**Research ids:** AI-04  
**Depends on:** AI-04

**Why**

Operators and judges cannot see whether the agent is on Gemini or the backup, or whether the breaker is open.

**Steps**

1. health.llm_status: {primary, backup, breaker_open, last_provider, fallbacks}
2. Header chip: 'Gemini' / 'Backup: Groq' / 'LLM off', i18n ka+en
3. Zod Health update

**Acceptance criteria**

- [ ] Breaker open -> chip shows backup
- [ ] Mock mode -> 'LLM off'

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/src/daraji_backend/agent/llm.py`
- `frontend/src/components/`
- `frontend/src/api/schemas.ts`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-71 Inspection detail API: samples, agreement, provider

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** fullstack  
**Research ids:** AI-57, AI-13  
**Depends on:** AI-57

**Why**

The verdict card shows the verdict but not that 3 samples agreed or that the backup model answered (degraded).

**Steps**

1. GET /api/orders/{order_id}/inspection: latest verdict audit entry (verdict + samples, agreement, degraded, provider, model)
2. VerdictCard: '3/3 agreed' badge, 'backup model: a person decides' note
3. i18n ka+en

**Acceptance criteria**

- [ ] Badge matches audit
- [ ] Degraded verdict shows the note

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/src/daraji_backend/orchestrator/service.py`
- `frontend/src/features/inspection/`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-73 Zod schema sync and live contract test for the new API fields

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** frontend  
**Research ids:** CLAUDE.md frontend rules  
**Depends on:** AI-69, AI-71

**Why**

New backend fields (provider, payments_enabled, llm_fallback, cost, inspection, error_kind) must be validated at the boundary and stay in sync with the backend.

**Steps**

1. Add schemas for every new response
2. Extend the live contract test to hit /api/health, /api/orders/{id}/cost, /api/orders/{id}/inspection
3. Fixtures updated

**Acceptance criteria**

- [ ] npm run build + lint + vitest pass
- [ ] Live contract test passes against a running backend

**Files**

- `frontend/src/api/schemas.ts`
- `frontend/src/api/*.test.ts`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

### AI-65 Admin token for /api/admin/* and /api/demo/*

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** fullstack  
**Research ids:** 03 section 6  
**Depends on:** none

**Why**

The kill switch and demo buttons have no auth: anyone who can reach the backend can stop payments or reset the demo.

**Steps**

1. ADMIN_TOKEN setting (empty = open, dev only; /api/health reports admin_open)
2. FastAPI dependency checks X-Admin-Token with secrets.compare_digest
3. Frontend: operator enters the token once, kept in sessionStorage (never in the bundle)
4. Tests: missing/wrong/right token

**Acceptance criteria**

- [ ] Wrong token -> 401, audited
- [ ] Empty ADMIN_TOKEN keeps the demo working
- [ ] No token in the JS bundle

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/src/daraji_backend/config.py`
- `backend/.env.example`
- `frontend/src/api/client.ts`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-66 Chat rate limit per session and per client

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** 04 section 3  
**Depends on:** none

**Why**

Each chat message costs up to 12 LLM calls; a loop or abuse drains the Gemini quota and triggers the backup.

**Steps**

1. In-memory sliding window: 10 messages/min per session, 30/min per client IP
2. 429 with Georgian detail and Retry-After
3. Audit rate_limited

**Acceptance criteria**

- [ ] 11th message in a minute -> 429
- [ ] Other sessions unaffected

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/tests/test_chat_api.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-67 Session TTL and memory cleanup

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** 01 section 4  
**Depends on:** none

**Why**

Shopper.sessions and usage._session_costs grow forever in memory until AI-20 persists sessions.

**Steps**

1. Track last_active per Session
2. tick(): drop sessions idle > 6 h (not busy), and their cost counters
3. Test with a fake clock

**Acceptance criteria**

- [ ] Idle session removed after TTL
- [ ] Busy session never removed

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `backend/src/daraji_backend/agent/usage.py`
- `backend/src/daraji_backend/orchestrator/service.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-68 Chat history and reset API

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** fullstack  
**Research ids:** 01 section 4  
**Depends on:** AI-20

**Why**

A page reload loses the transcript in the UI even though the backend still has the session.

**Steps**

1. GET /api/chat/{session_id}: user/agent text turns + events (no tool internals, no merchant raw text)
2. POST /api/chat/{session_id}/reset: clears the session (audited)
3. Frontend: hydrate transcript on load; 'new chat' button calls reset

**Acceptance criteria**

- [ ] Reload shows the conversation
- [ ] Reset clears server and UI state

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/src/daraji_backend/agent/shopper.py`
- `frontend/src/api/`
- `frontend/src/features/chat/`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-70 Usage API and cost widget

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** fullstack  
**Research ids:** AI-49, AI-54  
**Depends on:** AI-49

**Why**

llm_calls is recorded but only visible through SQL or per order.

**Steps**

1. GET /api/llm/usage?since=: by provider/model/purpose: calls, tokens, cost_usd, fallback rate, p95 latency
2. GET /api/chat/{session_id}/cost
3. Small widget on the audit page

**Acceptance criteria**

- [ ] Numbers match SQL over llm_calls
- [ ] No prompt text exposed

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/src/daraji_backend/orchestrator/db.py`
- `frontend/src/pages/`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-74 API reference for the AI endpoints

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** docs  
**Research ids:** API review  
**Depends on:** none

**Why**

The API map in docs/plans/frontend/README.md predates the AI endpoints; FastAPI routes have no tags or response models.

**Steps**

1. Add tags (agent, orders, admin, demo, llm) and summary to routes
2. Update the API map table with the new routes and fields

**Acceptance criteria**

- [ ] /docs groups routes by tag
- [ ] Table lists every route

**Files**

- `docs/plans/frontend/README.md`
- `backend/src/daraji_backend/orchestrator/app.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

### AI-72 Product and promo detail endpoints for the UI (sanitized)

**Epic:** E7 API and backend for the AI  
**Status:** done · **Tier:** P2 · **Effort:** S · **Area:** fullstack  
**Research ids:** AI-29  
**Depends on:** none

**Why**

The comparison table cannot show promo terms; the agent can.

**Steps**

1. GET /api/products/{merchant_id}/{product_id} and /promo/{promo_id} through quarantine_product and the filter
2. UI popover with typed fields only

**Acceptance criteria**

- [ ] Quarantined text never rendered

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `frontend/src/features/compare/`

**Research**

- docs/research/ai-agent/docs/plans/ai/A07-api-and-backend.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

## E8 Product research and cross-shop offers

When the user picks a product, the agent researches it at every shop and offers the same or an equivalent product elsewhere when it is better. Ranking: trusted shops first, then local Georgian shops, then the same model, then the cheapest after cashback, then the fastest delivery. Deterministic code (orchestrator/research.py); the LLM only explains. Plan: docs/plans/ai/A08-product-research.md.

### AI-79 Research engine: same or equivalent product at other shops, ranked

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** critical · **Effort:** M · **Area:** backend  
**Research ids:** user request 2026-12-05  
**Depends on:** none

**Why**

The agent compared only search results; it never checked whether the product the user picked is sold better elsewhere.

**Steps**

1. Same model by normalized model field; equivalent = same category, shared specific tags, 50-160% price band
2. Per offer: real vs claimed discount, cashback eligibility, delivery date, local profile, session trust
3. Sort key: (untrusted, not local, similar, effective price, delivery days); mandate limit and deadline mark offers ineligible
4. verdict keep | switch_recommended with Georgian reasons

**Acceptance criteria**

- [ ] B-104 X200 (fake discount, abroad) -> A-105 X200 (local, honest) recommended
- [ ] Local honest choice kept
- [ ] Blocked merchant never offered
- [ ] Merchant prose never in the result

**Files**

- `backend/src/daraji_backend/orchestrator/research.py`
- `backend/tests/test_product_research.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-80 research_product agent tool, prompt step and audit

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** critical · **Effort:** S · **Area:** backend  
**Research ids:** user request 2026-12-05  
**Depends on:** AI-79

**Why**

The agent must research after the user picks a product and offer the better option, asking before switching.

**Steps**

1. Tool with five-part description
2. Prompt step 3: research before reserve, offer best with reasons, ask unless told to buy the best
3. Event product_research + audit entry; out_of_stock merchants remembered as untrusted for the session

**Acceptance criteria**

- [ ] Tool emits event and audit
- [ ] Step label shows the better option

**Files**

- `backend/src/daraji_backend/agent/shopper.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-81 GET /api/products/research and merchant profiles (local vs abroad)

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** user request 2026-12-05  
**Depends on:** AI-79

**Why**

The UI and judges need the research without a chat, and ranking needs to know which shops are local.

**Steps**

1. profile block per merchant JSON {local, city, country}; get_merchant_profile MCP tool
2. Route with optional mandate_id for limit and deadline
3. Demo data: merchant A sells the same X200 honestly (A-105) with price history

**Acceptance criteria**

- [ ] Route returns 200 / 404
- [ ] Merchant B shows as shipping from abroad

**Files**

- `backend/src/daraji_backend/orchestrator/app.py`
- `backend/src/daraji_backend/merchants/core.py`
- `backend/src/daraji_backend/merchants/server.py`
- `backend/src/daraji_backend/merchants/data/*.json`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-82 Research card in the chat with 'ask the agent to buy this instead'

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** frontend  
**Research ids:** user request 2026-12-05  
**Depends on:** AI-80

**Why**

The research result must be visible, not only in the agent's prose.

**Steps**

1. Zod ResearchOffer + ProductResearchEvent
2. Card: chosen vs best, local badge, effective price, cashback, Georgian reasons
3. Button sends a chat message in the UI language

**Acceptance criteria**

- [ ] Card renders for switch_recommended and keep
- [ ] build + lint + vitest pass

**Files**

- `frontend/src/features/chat/research-card.tsx`
- `frontend/src/api/schemas.ts`
- `frontend/src/i18n/*.ts`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

### AI-87 No-silent-switch guard: the agent asks before buying the alternative

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** backend  
**Research ids:** A08 AI-80  
**Depends on:** AI-80

**Why**

The prompt says 'offer and ask', but nothing in code stops the agent from reserving the recommended alternative without the user's consent.

**Steps**

1. Remember the last research per session (chosen, best, verdict)
2. buy_best flag for the turn when the message says 'იყიდე საუკეთესო' / 'buy the best'
3. _t_reserve: reserving best (not chosen) without buy_best and without the user naming it this turn -> {ok:false, error: ask the user first}; audit switch_needs_consent
4. Tests: silent switch refused; switch after consent passes; buying the chosen product never blocked

**Acceptance criteria**

- [ ] Deterministic guard, not prompt text
- [ ] User's own choice never blocked

**Files**

- `backend/src/daraji_backend/agent/shopper.py`
- `backend/tests/test_product_research.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-88 Product research: README, audit label, demo script

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** P0 · **Effort:** S · **Area:** docs  
**Research ids:** A08 AI-84  
**Depends on:** AI-82

**Why**

Judges must see what is real (research code) vs mocked (merchants, profiles, price history), and the demo needs a scripted path.

**Steps**

1. README real-vs-mocked row for research
2. API table row for GET /api/products/research
3. Audit action label product_research (ka + en)
4. Demo script: pick the abroad X200 -> card 'buy local instead' -> accept -> normal policy path

**Acceptance criteria**

- [ ] Demo runs end to end on the emulator

**Files**

- `README.md`
- `docs/plans/frontend/README.md`
- `frontend/src/i18n/`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

### AI-83 'Research this' action on the comparison table

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** P1 · **Effort:** S · **Area:** frontend  
**Research ids:** user request 2026-12-05  
**Depends on:** AI-81, AI-82

**Why**

Users who browse the comparison table without the agent should get the same research.

**Steps**

1. useProductResearch(merchantId, productId, mandateId) hook over GET /api/products/research
2. Row action opens the ResearchCard in a popover/dialog

**Acceptance criteria**

- [ ] Popover shows the same result as the agent's card

**Files**

- `frontend/src/features/compare/`
- `frontend/src/api/endpoints.ts`
- `frontend/src/api/hooks.ts`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

### AI-84 Eval cases for research: offer the local honest equivalent, never switch silently

**Epic:** E8 Product research and cross-shop offers  
**Status:** done (cases 15-17 built and offline-tested; live run needs an LLM key) · **Tier:** P1 · **Effort:** S · **Area:** backend  
**Research ids:** user request 2026-12-05  
**Depends on:** AI-80, AI-46

**Why**

The live agent must call research_product after a pick and ask before switching.

**Steps**

1. Case: user picks B-104 -> must_call research_product, reply mentions merchant A, no purchase without confirmation
2. Case: user says 'buy the best' -> purchase from merchant A

**Acceptance criteria**

- [ ] Both cases pass with a real key

**Files**

- `backend/tests/evals/cases/`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-85 Trust signals across sessions from the audit log

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** P1 · **Effort:** M · **Area:** backend  
**Research ids:** user request 2026-12-05  
**Depends on:** AI-79

**Why**

Lies are remembered only inside one chat; a merchant that faked stock for many users should rank last for everyone.

**Steps**

1. Count reserve_failed (OUT_OF_STOCK) and P8 blocks per merchant over the last 7 days from the audit log
2. Mark untrusted above a threshold; show the count in trust_notes_ka

**Acceptance criteria**

- [ ] A merchant with repeated fake stock ranks last in a new session

**Files**

- `backend/src/daraji_backend/orchestrator/research.py`
- `backend/src/daraji_backend/audit/log.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._

### AI-86 More shops: a third local merchant MCP server

**Epic:** E8 Product research and cross-shop offers  
**Status:** done · **Tier:** P2 · **Effort:** M · **Area:** backend  
**Research ids:** user request 2026-12-05  
**Depends on:** AI-79

**Why**

Research is most convincing with more than two shops, including a cheap local one.

**Steps**

1. merchant_c.json (local, honest, cheaper on some items) on port 8103
2. MERCHANT_URLS includes it; golden set and research tests extended

**Acceptance criteria**

- [ ] Research ranks the cheap local shop first when trusted

**Files**

- `backend/src/daraji_backend/merchants/data/`
- `backend/run.sh`
- `backend/src/daraji_backend/config.py`

**Research**

- docs/research/ai-agent/docs/plans/ai/A08-product-research.md

_Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)._
