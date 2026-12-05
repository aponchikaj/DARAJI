# A01 LLM providers: Gemini primary, Groq backup

> **For agentic workers:** use subagent-driven-development or executing-plans; steps use checkboxes.

**Goal:** the agent and the Inspector keep working when Gemini fails (free-tier 429, 5xx, timeout) by answering from Groq, and the audit log says which provider answered.

**Architecture:** one interface for every provider in `agent/llm.py`: `chat(system, messages, tools) -> (content blocks, stop_reason)` and `json_from_images(system, prompt, images, schema) -> dict`. `GroqLLM` converts the Anthropic-shaped history to OpenAI chat-completions format. `FallbackLLM(primary, backup)` calls the backup only on retryable errors (`LLMError.retryable`), with a circuit breaker and a hard per-call timeout. `make_llm()` builds it from settings.

**Tech stack:** `google-genai` (Gemini), official `groq` SDK (AsyncGroq), pydantic-settings.

**Spec:** `docs/research/ai-agent/05-groq-fallback.md`, `04-evals-observability-and-vision.md` section 5, tasks AI-01..AI-13 in `docs/research/ai-agent/TASKS.md`.

## Global constraints

- Provider-specific code lives only in `agent/llm.py` (CLAUDE.md).
- Keys only in `backend/.env.local`; never logged, never in errors. Every new var goes into `backend/.env.example`.
- Refusals and invalid JSON never trigger a fallback (only `unavailable` errors do).
- Groq models verified on console.groq.com on 2026-12-05: `openai/gpt-oss-120b` (chat, production, no parallel tool calls), `openai/gpt-oss-20b` (classifier, production), `qwen/qwen3.8-27b` (vision, PREVIEW, max 3 images, image = 2048 input tokens). Strict `json_schema` needs every property required and `additionalProperties: false`; it cannot be combined with tools.
- A backup vision verdict must never auto-capture money (A05 / AI-13).

## Settings

| Var | Default | Meaning |
| --- | --- | --- |
| `LLM_PROVIDER` | `gemini` | primary: gemini, groq, anthropic, mock |
| `LLM_FALLBACK_PROVIDER` | empty | `groq` enables the backup |
| `GROQ_API_KEY` | empty | Groq key (backend/.env.local only) |
| `GROQ_MODEL` / `GROQ_VISION_MODEL` / `GROQ_CLASSIFIER_MODEL` | gpt-oss-120b / qwen3.8-27b / gpt-oss-20b | empty = default |
| `LLM_CALL_TIMEOUT_S` | 20 | outer bound per call; timeout = unavailable |
| `LLM_BREAKER_FAILURES` / `LLM_BREAKER_COOLDOWN_S` | 3 / 30 | skip Gemini after N failures for T seconds |
| `LLM_FORCE_FALLBACK` / `LLM_FAULT_INJECT` | false / empty | demo switches (settings only, never HTTP) |

## Tasks

- [x] **AI-01** Error taxonomy: `LLMError.kind` (unavailable, refused, truncated, invalid, auth) and `.retryable`.
- [x] **AI-02** Settings + `.env.example`.
- [x] **AI-03** `GroqLLM` with history conversion (Gemini `raw` thought signatures are ignored and rebuilt from blocks).
- [x] **AI-04** `FallbackLLM` + circuit breaker + `make_llm` wiring; `last_provider` / `last_model` for the audit.
- [x] **AI-05** Per-call timeout.
- [x] **AI-06** Fault injection (`LLM_FAULT_INJECT`, `LLM_FORCE_FALLBACK`).
- [x] **AI-07** Offline tests (`tests/test_llm_groq.py`) + live smoke marked `llm`.
- [ ] **AI-08** Inspector rehearsal on the Groq vision model with a real key: send `demo_assets/mock_broken.jpg` and `mock_ok.jpg`, validate with `Verdict`. If strict mode rejects the schema, disable vision fallback.
- [x] **AI-09** Once Groq answered in a turn, the rest of that turn stays on Groq (Gemini 3 rejects rebuilt function calls without thought signatures).
- [ ] **AI-10** Token budget for Groq free tier (about 8K TPM on gpt-oss): count tokens of system + tools + masked history, send slim tool descriptions on the backup.
- [x] **AI-11** UI "backup model" badge (frontend reads `provider` from the chat reply).
- [x] **AI-12** README section "AI: models, agent and safety".
- [ ] **AI-13** Backup vision verdict fails closed (no `capture_full`); needs Jaba review (settlement).

## Verify

```bash
cd backend
uv run pytest -q tests/test_llm_groq.py tests/test_llm_errors.py tests/test_llm_gemini.py
GROQ_API_KEY=... uv run pytest -q -m llm tests/test_llm_groq.py      # live smoke
uv run python -m scripts.check_llm --provider groq                   # never prints the key
uv run python -m scripts.check_llm --force-fallback
```

## Demo runbook (live resilience)

1. `backend/.env.local`: `LLM_FALLBACK_PROVIDER=groq`, `GROQ_API_KEY=...`; restart the backend.
2. Normal chat: answers come from Gemini; audit `tool:*` entries carry `provider: gemini`. Rehearse first with `check_llm --provider groq` and `--force-fallback`.
3. Set `LLM_FAULT_INJECT=429` (or `LLM_FORCE_FALLBACK=true`), restart, send a message: the agent still answers; the chat bubble shows "სარეზერვო მოდელი / Backup model"; audit entries show `provider: groq`.
4. Line for judges: "Gemini's quota ran out mid-demo; the agent switched to the backup model behind the same Policy engine. The money rules did not change, because the LLM never moves money."
