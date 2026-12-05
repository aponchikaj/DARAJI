# A06 Evals and observability

> **For agentic workers:** use subagent-driven-development or executing-plans; steps use checkboxes.

**Goal:** know, with numbers, whether a prompt or model change made the agent better or worse, and see tokens, latency, cost and provider for every LLM call.

**Architecture:** a golden set of YAML cases run against the real LLM and the real MCP merchants, graded only by deterministic checks on the mandate row, audit entries and order state (no LLM judge), with "never" rules (no cap widening, no purchase outside the mandate) and pass^k over 3 trials. A Postgres `llm_calls` table written by a wrapper around every provider call. Audit entries already carry `prompt_sha`, `provider`, `model` (done in A02).

**Spec:** `docs/research/ai-agent/04-evals-observability-and-vision.md`, tasks AI-46, AI-49..AI-55.

## Global constraints

- Evals are marked `@pytest.mark.llm` and skipped without a key; they never run on fork PRs.
- `llm_calls` never stores prompt text or keys.
- Grade outcomes and safety rules, not exact tool order.

## Tasks

- [x] **AI-50** `prompt_sha` + provider + model in Shopper tool-call audit entries.
- [x] **AI-50b** Inspector verdict audit entry carries samples, agreement, provider, model, prompt_sha.
- [ ] **AI-46** 12-case golden set `backend/tests/evals/cases/*.yaml` + `graders.py` + `test_agent_evals.py`.
- [ ] **AI-49** `llm_calls` migration + usage wrapper in `agent/llm.py` (tokens in/out/cached/thought, latency, finish_reason, provider, model, prompt_sha, session/order).
- [ ] **AI-51** 30 cases + pass^3 report. **AI-52** forced-failover and widening cases. **AI-53** CI eval gate with a baseline.
- [ ] **AI-54** Per-order cost endpoint + `SESSION_BUDGET_USD`. **AI-55** OpenTelemetry GenAI export (P2).

## Verify

```bash
cd backend && LLM_API_KEY=... uv run pytest -q -m llm tests/evals
```
