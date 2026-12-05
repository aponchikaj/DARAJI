# DARAJI AI plan

Owner: Lazare (AI work spans `backend/`, Nika's folder: coordinate before merging to `main`; `contracts.py` and `policy/settlement.py` changes need Nika + Jaba). Branch: `lazare`. Written 2026-12-05.

Research and the full 62-task list: `docs/research/ai-agent/` (`TASKS.md`, `tasks.json`). One plan per workstream here; each lists what is done (as built) and the remaining steps.

| Plan | Workstream | Done now | Next |
| --- | --- | --- | --- |
| [A01](A01-providers-gemini-groq.md) | Gemini primary, Groq backup | AI-01..07, AI-11 | AI-08 live vision rehearsal, AI-10 Groq TPM budget, AI-13 |
| [A02](A02-agent-loop-and-context.md) | Agent loop and context | AI-14..18, bilingual replies | AI-19 thinking level, AI-20 sessions in Postgres, AI-21 prepare_checkout |
| [A03](A03-search-and-rag.md) | Search and RAG | AI-26..31 | AI-32 embedding bake-off, AI-33/34 hybrid search, AI-35 KB |
| [A04](A04-security-and-ap2.md) | Security and AP2 | AI-37, AI-38 (reason), AI-40 + console button, AI-41 | AI-39 red-team suite, AI-42 intent match |
| [A05](A05-inspector-vision.md) | Inspector | AI-57 (3-sample agreement) | AI-56 reference image, AI-58 labeled photo set |
| [A06](A06-evals-and-observability.md) | Evals and observability | AI-50 (shopper + inspector audit) | AI-46 golden set, AI-49 llm_calls |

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
