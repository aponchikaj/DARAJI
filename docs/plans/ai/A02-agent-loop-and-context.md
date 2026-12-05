# A02 Agent loop and context engineering

> **For agentic workers:** use subagent-driven-development or executing-plans; steps use checkboxes.

**Goal:** the Shopper makes fewer wrong tool calls and wasted steps, understands Georgian relative dates, answers in Georgian or English, and keeps context small as a chat grows.

**Architecture:** the system prompt is fixed per process (byte-stable for caching) and holds the rules, process, language rule and FAQ. Per call, `agent/context.py:view_for_llm` builds a copy of the stored history: old tool results are masked to ids and outcomes, and a `<state>` block (Tbilisi date and weekday, reply language, spotlight marker, mandate, open checkouts, blocked merchants, last decision) is attached to the current user turn. The stored history is never rewritten. Tool descriptions follow what / when / prerequisite / returns / errors. A deterministic pre-purchase check gives actionable errors before Policy is asked.

**Spec:** `docs/research/ai-agent/01-agent-architecture-and-context.md`, tasks AI-14..AI-25.

## Global constraints

- Single agent; no sub-agents (comparison is deterministic code, Policy is the safety boundary).
- The agent never gets a payment tool. `request_purchase` stays the only purchase path.
- The language of the user's message wins (Georgian letters -> ka, Latin -> en); the UI language is the fallback for messages with no letters.
- Backend fixed texts (`reasons_ka`, errors, step labels) stay Georgian (CLAUDE.md); the frontend renders them with `<Ka>`.

## Tasks

- [x] **AI-14** `util/clock.py` (`now_tbilisi`, `today_tbilisi`, weekday names) and the `<state>` block each turn. `date.today()` replaced in the shopper; gateway uses the same clock (A04).
- [x] **AI-15** Tool descriptions rewritten (English, five parts each); system prompt restructured into rules / process / language / FAQ with the key rules repeated at the end.
- [x] **AI-16** Pre-purchase check: unknown checkout, missing mandate, unsigned (draft) mandate, total above the mandate -> `{ok:false, error, hint}` without calling the service.
- [x] **AI-17** Bilingual replies: `POST /api/chat` takes `lang`; `detect_language()` picks the message language; prompt rule "answer in reply_language, switch when the user switches".
- [x] **AI-18** Observation masking of tool results older than the last 2 rounds.
- [x] **AI-29 (from A03)** `get_promo_terms` tool; **AI-31** FAQ in the prompt; **AI-50 (from A06)** `prompt_sha`, provider and model in every `tool:*` audit entry.
- [ ] **AI-19** Gemini `thinking_config` for the tool loop; measure median step latency before and after on 3 scenarios (needs AI-49 `llm_calls`).
- [ ] **AI-20** Persist chat sessions in Postgres (migration via `daraji_admin.schema_steps`, RLS on; store blocks, not provider `raw`).
- [ ] **AI-21** `prepare_checkout` = reserve + create_checkout in one tool (one step less per purchase).
- [ ] **AI-22** Summarization compaction at a token threshold.
- [ ] **AI-23** Georgian quality eval: 20 prompts, Georgian-only vs English-instruction prompt, Gemini vs Groq.
- [ ] **AI-24** SSE stream (P2). **AI-25** explicit preference memory (P2).

## Verify

```bash
cd backend && uv run pytest -q tests/test_agent_context.py tests/test_shopper.py
```

Covered: Tbilisi day rollover at 23:30 UTC, state block fields, masking keeps tool_use/tool_result pairs and never mutates history, state only on the current turn, forged spotlight tags stripped, prompt hash changes, English message in Georgian UI, unsigned-mandate purchase blocked before the service, promo terms typed and spotlighted.
