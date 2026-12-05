# DARAJI AI layer: current state (2026-12-05)

What the AI side of DARAJI is today, read from the code on branch `lazare` (commit `1e469d9`). This is the baseline the research files (01-04) and the task plan (`TASKS.md`) improve on.

## Product in one paragraph

DARAJI is a Georgian-speaking shopping agent for sales. The user states a need ("ყურსასმენი 300 ლარამდე, პარასკევამდე"), the agent drafts an open mandate, the user signs it, the agent searches two MCP merchants, compares real vs claimed discounts, reserves, gets a merchant-signed checkout and calls `request_purchase`. A deterministic Policy engine (P1-P10) decides ALLOW / NEEDS_APPROVAL / DENY and only it can reach the TBC payment adapter, which creates a `preAuth` hold. After delivery a vision Inspector describes the photos; a settlement table decides capture, partial capture, release or human review.

## Stack (AI-relevant)

| Layer | What | Where |
| --- | --- | --- |
| LLM providers | Gemini via `google-genai` (default `gemini-3.5-flash-lite`), Claude via `anthropic` (default `claude-opus-5`), `mock` | `backend/src/daraji_backend/agent/llm.py` |
| Agent loop | Hand-rolled tool loop, Anthropic-shaped history, `AGENT_MAX_STEPS=12` | `agent/shopper.py` `Shopper._chat` |
| Tools (6) | `propose_mandate`, `search_products`, `get_product`, `reserve`, `create_checkout`, `request_purchase` | `agent/shopper.py` `TOOLS` |
| Merchants | 2 FastMCP servers (streamable HTTP, :8101/:8102), shared `MerchantCore`, B lies | `merchants/server.py`, `merchants/core.py`, `merchants/data/*.json` |
| Vision | `LLMInspector.inspect`: one call, strict JSON schema verdict | `agent/inspector.py` |
| Injection filter | Structural quarantine + regex (ka/en) + optional LLM classifier (`INJECTION_CLASSIFIER`) | `policy/injection.py`, `llm.classify_instruction` |
| Guardrails | Policy P1-P10 pure functions, gateway, settlement table | `policy/rules.py`, `policy/gateway.py`, `policy/settlement.py` |
| AP2 imitation | ES256 JWTs: mandate, checkout, payment mandates, receipts | `ap2/mandates.py`, `ap2/bundle.py` |
| Audit | Postgres append-only, SHA-256 hash chain; one entry per tool call | `audit/log.py` |
| Frontend | Chat with live tool steps (polls `/api/chat/{id}/steps`), policy panel, approval, photos, human console, audit view | `frontend/src/...` |

## What is good already

- The core invariant is structural, not prompt-based: the agent has no payment tool; `request_purchase` goes through Policy. A fully manipulated agent still cannot pay outside the mandate.
- Merchant free text is quarantined: `get_product` only returns the description after the filter; search results are typed fields plus our own computed `real_discount_pct`.
- The Inspector only describes; money decisions live in `policy/settlement.py` with confidence threshold, attempt limits and fraud signals checked in code first.
- Provider abstraction is clean (one file), Gemini retry with `RetryInfo`, refusal handling, thought signatures preserved.
- Every tool call is audited; the loop limit hands off to a human.

## Gaps (what the research targets)

### Agent loop and context
1. **Unbounded history.** `Session.messages` grows forever; no compaction, no token budget, no observation masking of old tool results.
2. **No state block.** Mandate, active checkout, blocked merchants and order state live only in history. The model re-derives state each turn.
3. **Thin tool descriptions.** One Georgian line each; no "when to use", no return shape, no error codes and recovery hints.
4. **Date handling.** `date.today()` (server local) is prepended to each user message; no weekday, no Asia/Tbilisi timezone, so "პარასკევამდე" depends on the model doing calendar math.
5. **No prompt caching** (Gemini implicit/explicit cache, Anthropic `cache_control`).
6. **Sessions are in memory** (`Shopper.sessions` dict): lost on restart, not shared across workers.
7. **No streaming** of the final reply; UI polls steps.
8. **No pre-purchase self-check** (plan/reflect step) before `request_purchase`.
9. **Promo terms are invisible to the agent** (`get_promo_terms` exists on MCP but is not a Shopper tool), so P7 cashback reasoning cannot be explained.

### Retrieval / RAG
10. **Search is substring matching** (`MerchantCore.search_products`: words longer than 2 chars over name+category+tags). No semantic match, no transliteration ("airpods" / "ეარპოდსი"), no ranking.
11. **No knowledge base** for user questions (how the hold works, return rights, TBC flow, cashback terms).
12. **No user memory/preferences** across sessions.

### Security
13. **Typed fields are not filtered.** Product `name`, `model`, `color` and promo text are passed through; a malicious merchant can put an instruction in the name.
14. **Tool results are not datamarked** (no provenance wrapper telling the model "this is merchant data").
15. **MCP tool schemas are not pinned**; a malicious merchant server could change tool descriptions (rug pull).
16. **Inspector image injection** (text written on the item or in the photo) relies only on one prompt sentence.
17. **No red-team suite against the real LLM**; tests use scripted fake LLMs.

### Evals and observability
18. **No real-LLM evals** (only `ScriptedLLM` in `tests/test_shopper.py` and mock scenarios T1-T12).
19. **No LLM telemetry**: tokens, cached tokens, latency, cost, stop reason, prompt version are not recorded.
20. **No model fallback** between Gemini and Claude when one provider fails mid-demo.
21. **Inspector reliability**: single sample, verbalized confidence used as a hard threshold, no catalog reference image, no perceptual-hash for edited/reused photos (only exact SHA-256).

## Provider decision (2026-12-05)

- **Primary:** Gemini (`google-genai`), as today.
- **Backup:** Groq (OpenAI-compatible API, `GROQ_API_KEY`). Used when Gemini fails (429 quota, 5xx, timeout, refusal). Not implemented yet: `config.py` allows only `gemini | anthropic | mock` and `make_llm` returns one provider. Claude stays in code but is no longer the planned fallback. Details: `05-groq-fallback.md`.

## Constraints that shape every task

- Deadline: video + public repo Sun 6 Dec 15:00. Code freeze for features per the team plan; after that only bug fixes. Anything not demo-critical is P1/P2 (post-hackathon).
- Ownership: AI code lives in `backend/` (Nika). Tasks are assigned to Lazare as requested; any change to `backend/` or `contracts.py` needs Nika + Jaba agreement (CLAUDE.md "Stay in your own folder").
- Never break: LLM never moves money, Policy independence, audit log, one failure scenario, human approval.
- Public repo: no keys in code or docs.
