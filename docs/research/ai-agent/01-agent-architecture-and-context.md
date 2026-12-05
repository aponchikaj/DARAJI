# DARAJI agent architecture, context engineering and memory

Date: 2026-12-05. Provider plan (team decision 2026-12-05): primary Gemini via google-genai, backup Groq via its OpenAI-compatible API; Claude is no longer the planned fallback. Groq specifics live in `05-groq-fallback.md` and are only referenced here. Scope: Shopper tool loop (`backend/src/daraji_backend/agent/shopper.py`, `agent/llm.py`). Sources were fetched on the research date; anything not confirmed is marked "(unverified)".

## TL;DR

- Stay single-agent. The task is a short, mostly sequential tool chain (propose, search, reserve, checkout, purchase) and the safety boundary is the Policy engine, not agent topology. Anthropic's own guidance is to start simple and add agents only when needed ([Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)). Do not add a Negotiator or Comparator sub-agent before the demo.
- Biggest correctness gap: `date.today()` (server-local date, `shopper.py:210`) is injected into every user message, and nothing carries mandate or order state except raw history. Add a per-turn `<state>` block with Asia/Tbilisi date, weekday, mandate terms and checkout ids (P0, S).
- History is an unbounded list and never trimmed. Add observation masking (shrink old tool results) first, summarization compaction later (P1).
- Prompt caching will not help today: the Shopper prefix (system + 6 tools) is likely well under the 4,096-token minimum Google lists for Gemini 3.x Flash class models ([Gemini caching](https://aistudio.google.com/docs/caching)). Keep the prefix stable and put volatile text last so it works when the prompt grows. Groq caching behavior: see `05-groq-fallback.md` (unverified here). The Anthropic path is now legacy.
- Provider switch risk: the history is Anthropic-shaped and only `GeminiLLM` converts it. A `GroqLLM` needs a second converter to OpenAI chat-completions (`tool_calls` on assistant messages, `role: "tool"` results with `tool_call_id`). Add a shared round-trip test over one recorded session for both converters (P0 if Groq is the demo fallback).
- Memory: for the hackathon, no memory framework. A small Postgres `user_preferences` key-value table plus a state block is enough, and Mem0 or Letta are P2 ([Vectorize comparison](https://vectorize.io/articles/mem0-vs-letta)).
- Add a deterministic pre-purchase check (code, not a second LLM call) that compares the checkout to the mandate and the chosen product; the LLM reflection step is optional. The Policy engine already covers the hard rules (P1-P10).
- Streaming: the UI already polls `/api/chat/{id}/steps`. SSE would be cleaner, but polling works. Do not rewrite before the demo (P2).
- Georgian: Gemini 3 Flash shows a measurable drop on low-resource languages (79.4 vs 93.0 average, [source](https://www.arxiv.org/pdf/2602.10661)). Keep tool names, enums and schema keys in English, keep the Georgian prompt short and concrete, and verify Georgian output with a small fixed test set (P1).

## 1. Single-agent tool loop, workflow vs agent, sub-agents

Findings
- Anthropic separates workflows (predefined code paths) from agents (LLM directs its own tool use), recommends the simplest option that works, and warns that agents bring higher cost and compounding errors, so they should run with guardrails and human checkpoints. Orchestrator-workers fits tasks whose subtasks are unpredictable; evaluator-optimizer fits cases where feedback measurably improves the output ([Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)).
- Sub-agents are one of three long-horizon techniques (with compaction and note-taking), useful when focused subtasks return compressed results ([Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)).
- Tool design: few, non-overlapping, self-contained tools; consolidate where it removes round trips ([Writing tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)).

Gap in DARAJI today
- `Shopper._chat` is a clean hand-rolled loop with a step cap (`MAX_STEPS`, `AGENT_MAX_STEPS`) and a loop-limit audit entry. Structurally fine. Six tools, no overlap. `search_products` already consolidates both merchants into one call (good).
- Weak spot: the happy path needs `reserve` then `create_checkout` then `request_purchase` as three model-driven calls with ids copied through the model. These are deterministic follow-ups the model can only get wrong.

Recommendation
- Keep single-agent. Comparison is already deterministic code (`compare_products`), so a Comparator sub-agent would only add latency and an extra injection surface. A Negotiator has no counterpart (merchants are fixed-price MCP servers); it is a P2 idea only if merchants gain offer tools.
- Optional P1 consolidation: a single `prepare_checkout(merchant_id, product_id)` tool that runs reserve + create_checkout and returns `checkout_id` or the OUT_OF_STOCK error. Fewer steps, fewer id-copy errors. Keep `request_purchase` separate and last so the invariant stays visible.
- Effort S-M. Priority: P1 (consolidation), none for sub-agents.

## 2. Context engineering for this loop

Findings
- Context is a finite attention budget; the system prompt should sit at the "right altitude" (specific, not brittle if-else); retrieve just in time instead of preloading ([Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)).
- Tool descriptions are among the highest-leverage edits; responses should offer concise vs detailed shapes, use meaningful identifiers, and errors should say what to do next ([Writing tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)).
- Edge placement: the long-context literature reports that models use information at the start and end of a prompt better than the middle (Liu et al., "Lost in the Middle", 2023; not re-fetched, unverified for current models). Cheap to follow: put the non-negotiable rules last in the system prompt and restate the mandate in the per-turn state block.

Gap in DARAJI today
- `SYSTEM` (`shopper.py:22`) is structured as a numbered how-to plus rules; rules are at the end already (good). It does not state the order of operations as a hard sequence, nor what to do on each error (OUT_OF_STOCK is covered in step 3; DENY is covered in the tool result `next`).
- Tool descriptions are one line each, describe what but not when or what comes back. Example: `get_product` does not say it is only needed when `search_products` data is insufficient; `reserve` does not say it is a prerequisite for `create_checkout` and returns a `reservation_id`.
- Tool results are good: `search_products` whitelists typed fields and adds a `note`; errors return `{"ok": false, "error": ...}` in Georgian. `create_checkout` returns a trimmed claim set (good).
- History: `s.messages` grows without bound; every tool result stays verbatim.
- State: nothing tells the model the current mandate status, active checkout ids, or last decision except scrolling history. The `[დღეს არის ...]` prefix is a one-field state block.

Recommendation
1. Per-turn state block, prepended to the user turn (not the system prompt, so the system prefix stays cacheable):
```python
def state_block(s: Session, now: datetime) -> str:
    m = s.mandate_terms  # store MandateTerms on Session when proposed/confirmed
    return (
        "<state>\n"
        f"now: {now:%Y-%m-%d %A %H:%M} Asia/Tbilisi\n"
        f"mandate: {m.model_dump_json() if m else 'none'}; status: {s.mandate_status}\n"
        f"open_checkouts: {list(s.checkouts)}\n"
        f"last_decision: {s.last_outcome or 'none'}\n"
        "</state>\n"
    )
```
2. Rewrite tool descriptions in a fixed template: what, when to call, prerequisites, returns, errors. Descriptions may stay Georgian but keep identifiers (`checkout_id`, `ALLOW`) in English.
3. Observation masking: before each `llm.chat`, replace tool_result content older than the last 2 tool rounds with a one-line summary (`{"ok":true,"items":"4 items, omitted"}`), keeping `tool_use_id` pairing intact (required by both providers).
4. Summarization compaction only when `len(messages) > N` (e.g. 30) or tokens above a threshold: summarize everything before the last user turn into one `<summary>` user message. Keep mandate and checkout ids in the state block rather than the summary, so they survive exactly.
5. Dates and Georgian relative expressions: compute `now` with `zoneinfo.ZoneInfo("Asia/Tbilisi")` (the server may run in UTC, so `date.today()` can be a day off around midnight). For "პარასკევამდე" (by Friday) the state block gives the weekday, and the prompt says: "resolve relative dates against `now`; if the user says a weekday, use the next such date, and echo the resolved ISO date back to the user for confirmation." Better still for correctness: have `propose_mandate` return the weekday of `deadline`, so the confirm screen exposes mistakes. Note `policy/gateway.py:79` also uses `date.today()` for P3; make both use one `tbilisi_today()` helper.
- Effort: state block S, tool descriptions S, masking S, compaction M. Priority: state block + timezone P0; descriptions P0 (cheap, 30 min); masking P1; compaction P1.

## 3. Prompt caching

Findings
- Gemini: implicit caching is on by default for 2.5+ models, no storage fee, with discounts of 90% (Gemini 3.x) to 95% (Gemini 4 family); minimum 4,096 tokens for the Gemini 3.x Flash and Pro entries listed, 2,048 for 2.5; best-effort retention up to 24h. Guidance: keep `thinking_level`, `tools`, `system_instruction` fixed, and put timestamps and the current question in the last content block. Explicit caching (manual TTL) exists on Gemini 3 and 2.5 via GenerateContent ([Gemini caching](https://aistudio.google.com/docs/caching)). The page does not list `gemini-3.5-flash-lite` by name, so its threshold is (unverified).
- Anthropic (legacy path, kept for reference): order is tools, system, messages; top-level `cache_control={"type":"ephemeral"}` (automatic) or per-block breakpoints; 5m TTL default, 1h optional; cache write 1.25x (5m) or 2x (1h), reads about 0.1x or less; minimums from 512 up to 4,096 tokens depending on model; changing tool definitions or `tool_choice` invalidates the cache; do not put a timestamp before the breakpoint ([Claude caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)).

Gap in DARAJI today
- `GeminiLLM.chat` and `LLM.chat` pass no cache config; implicit caching still applies on Gemini automatically if the prefix is large enough. The system prompt is stable, but the date lives in the user message (good: it does not break the prefix). Georgian text tokenizes heavily, so the real token count is probably higher than the line count suggests, but I did not measure it (unverified). The Inspector prompt and the injection classifier prompt are also short.

Recommendation
- P0: nothing to build. Do not spend demo-eve time on explicit caches.
- P1: log usage so you know: Gemini `response.usage_metadata.cached_content_token_count`; for Groq read its usage fields per `05-groq-fallback.md`. Add to the app log per step.
- P1: keep `tools` and `system` byte-stable (no f-string timestamps, no re-ordering) and keep `thinking_level` fixed, as Google advises. The Anthropic `cache_control` option is only relevant if the legacy path is revived.
- Effort S. Priority P1.

## 4. Memory

Findings
- Letta (MemGPT lineage) runs the agent inside a tiered, agent-editable memory; Mem0 is an add-on layer over vector, graph and key-value stores and is easier to bolt onto an existing loop ([Vectorize comparison](https://vectorize.io/articles/mem0-vs-letta), vendor-authored, treat benchmark claims with care; [Letta forum comparison](https://forum.letta.com/t/agent-memory-letta-vs-mem0-vs-zep-vs-cognee/88)).
- Anthropic describes structured note-taking (agent writes notes to external storage and reads them back) as a low-complexity form of long-term memory ([Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)).

Gap in DARAJI today
- Session is an in-memory dict (`Shopper.sessions`); a backend restart loses the chat, the checkout JWT cache (`s.checkouts`) and the mandate link. No user identity exists (the project has no auth by design), so cross-session memory has no key to hang on.

Recommendation
- Short term (hackathon): keep sessions in memory; make sure the demo does not restart the backend between steps. If time allows (P1), persist `Session` (messages as JSON, mandate_id, checkouts) to a `daraji.chat_sessions` table via the migration mechanism in CLAUDE.md, so the chat survives reloads.
- Long term (P2): a `user_preferences(user_key, key, value, updated_at, source_turn)` table with an explicit allowlist of keys (preferred brands, budget ceiling habit, language, size). Load into the state block, write only through a `remember_preference` tool whose output the user sees and can delete. Treat Mem0 or Letta as a later upgrade if free-text recall is needed; both add infra and a data-processor to disclose.
- Privacy: no card data or TBC identifiers in memory (matches the current prompt rule), store only preferences the user stated, show and delete controls, retention limit, and never write merchant text into memory (injection persistence risk). Georgian personal data law specifics (unverified) should be checked before any production use.
- Effort: persistence M, preferences table M, Mem0/Letta L. Priority: P1 for persistence, P2 for the rest.

## 5. Planning, reasoning, reflection, parallel calls

Findings
- Gemini `thinking_level` options run from `minimal` to `xhigh`; thinking tokens count against `max_output_tokens`, so lower the level rather than truncate; in stateless mode thought blocks must be resent unchanged ([Gemini thinking](https://aistudio.google.com/docs/thinking)). The doc describes Gemini 4 defaults; the default for `gemini-3.5-flash-lite` (unverified).
- Anthropic recommends visible planning steps for transparency ([Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)).

Gap in DARAJI today
- `GeminiLLM.chat` sets no `thinking_config` (the Inspector path uses `LOW`/`MEDIUM`), so the Shopper runs at the model default; `LLM.chat` (Anthropic, now legacy) uses `effort: medium`; a Groq backend has no Gemini-style thinking levels (see `05-groq-fallback.md`), so keep any thinking setting inside `GeminiLLM`. `max_output_tokens=16000` shared with thinking is fine.
- The loop executes multiple tool_use blocks sequentially (`for tu in tool_uses`), which is safe and ordered. Parallel calls are only useful for reads (two `get_product`), and the step labels/audit would be unaffected.
- No self-check before `request_purchase`.

Recommendation
- Set `thinking_level="LOW"` for tool-loop steps and `MEDIUM` only for the final comparison/justification step if latency feels slow; measure on the 3 demo scenarios (P1, S). Keep identical across requests so caching stays valid.
- Pre-purchase check as code (P0 candidate if time): in `_t_request_purchase`, before calling the service, verify `checkout.total <= mandate.max_amount`, `merchant not blocked`, `checkout_id in s.checkouts`; return a Georgian error naming the failed condition. This duplicates P1-P5 deliberately as a fast fail and as a better user message, but the Policy engine remains authoritative. Do not add a second LLM "critic": it adds latency and cannot be trusted for safety anyway.
- Explicit plan step: ask the model to state a one-line plan before the first tool call (already visible via step labels). Low value; skip.
- Parallel tool calls: allow, since the loop already handles several tool_use blocks; run reads concurrently with `asyncio.gather` only for `get_product` (P2).
- Effort S. Priority P1 (thinking level), P0 optional (pre-check).

## 6. Streaming and tool-progress UX

Findings
- Common pattern across agent UIs: stream text tokens and emit structured events for tool start and tool end, so the UI renders a step list (Anthropic and Gemini SDKs both stream; tool events are assembled client-side). Specific product citations for this claim were not collected (unverified).

Gap in DARAJI today
- Replies arrive whole; live progress is polled via `steps_since` (`shopper.py:259`), which already carries Georgian `label_ka` and `result_ka` (good UX content). The frontend polls only while a message runs.

Recommendation
- Keep polling for the demo. Post-hackathon, add `GET /api/chat/{id}/events` as SSE emitting `step_start`, `step_done`, `text_delta`, `final`, reusing `_step_start/_step_done`; then stream the final answer with `generate_content_stream` / `messages.stream`. Note the thought-signature requirement: with Gemini streaming, accumulate parts and rebuild `GeminiContent.raw` from the final chunks.
- Effort M. Priority P2.

## 7. Bilingual agent (Georgian default, English)

Findings
- Gemini-3-Flash scores 93.0 on high-resource and 79.4 on low-resource language sequences in one multilingual evaluation ([arXiv 2602.10661](https://www.arxiv.org/pdf/2602.10661), as summarized by search; the cited sentence concerns a multi-language benchmark, not Georgian alone, so treat as an indicator).
- Georgian-specific: GeoLogicQA reports 64% to 83% accuracy for evaluated LLMs including Gemini 2.5 Flash on Georgian logical reasoning ([ACL LowResNLP 2025](https://aclanthology.org/2025.lowresnlp-1.13/)); a syntactic evaluation found models struggle with the Georgian ergative case ([arXiv 2602.10661](https://arxiv.org/html/2602.10661v1)). No benchmark for `gemini-3.5-flash-lite` on Georgian was found (unverified).

Gap in DARAJI today
- `SYSTEM` is entirely Georgian and tells the model to always speak Georgian. English UI users would still get Georgian answers from the agent. Tool schemas use English keys with Georgian descriptions. No language field in the state.

Recommendation
- Pass `ui_lang` from the frontend with each chat request, put `reply_language: ka|en` in the state block, and change the rule to "reply in `reply_language`; if the user writes in the other language, follow the user". Detection by the model is sufficient for two languages; no separate detector needed.
- Keep instructions in Georgian only where wording is user-facing; the structural rules (order of tools, invariants) may be written in English with Georgian output required. This is a hypothesis, not a measured result: run a fixed set of about 20 prompts (budget, deadline "პარასკევამდე", refusal on over-limit, injected merchant text) against both prompt variants and compare tool-call correctness. Cheap and decisive (P1).
- Backend strings already Georgian-only (`reasons_ka`); frontend renders them with `<Ka>`. Keep it.
- Spot-check for Georgian grammar weak points (case endings with amounts: "50 ლარამდე", "პარასკევამდე") in the demo script and rehearse those exact utterances before filming.
- Effort S. Priority P0 for `reply_language` if the demo shows English mode; P1 for the A/B eval.

## Recommended task list

| id | title | priority | effort | files | acceptance criteria |
| --- | --- | --- | --- | --- | --- |
| ARCH-01 | Tbilisi clock helper + state block per turn | P0 | S | `agent/shopper.py`, `policy/gateway.py`, new `util/clock.py` | `now` uses `ZoneInfo("Asia/Tbilisi")`; each user turn begins with `<state>` (date, weekday, mandate, open checkouts, last decision); test: with the clock frozen at 23:30 UTC, "today" is the next Tbilisi day |
| ARCH-02 | Rewrite tool descriptions (what/when/prereq/returns/errors) | P0 | S | `agent/shopper.py` (`TOOLS`) | every tool description has the 5 parts; 3 demo scenarios still pass |
| ARCH-03 | Deterministic pre-purchase check in `_t_request_purchase` | P0 | S | `agent/shopper.py` | over-limit or unknown checkout returns a specific Georgian error without calling the service; Policy tests unchanged |
| ARCH-04 | `reply_language` in state, English replies in EN mode | P0 | S | `agent/shopper.py`, chat route, frontend chat call | UI in EN gets English replies; KA default unchanged; `reasons_ka` still rendered Georgian |
| ARCH-05 | Observation masking of old tool results | P1 | S | `agent/shopper.py` | after 2 rounds, old tool_result bodies shrink to one line; tool_use/tool_result pairing intact on both providers |
| ARCH-06 | Thinking level for the tool loop | P1 | S | `agent/llm.py` | `thinking_config` set in `GeminiLLM.chat`; median step latency measured before/after on 3 scenarios |
| ARCH-07 | Cache usage logging (Gemini, Groq) | P1 | S | `agent/llm.py` | usage fields logged per step; cache hit visible once prefix exceeds the minimum |
| ARCH-15 | Groq history converter + round-trip test | P0 | M | `agent/llm.py`, `tests/` | Anthropic-shaped history converts to OpenAI tool-call format and back; one recorded 3-scenario session passes on Gemini and Groq; details in `05-groq-fallback.md` |
| ARCH-08 | Persist sessions to Postgres | P1 | M | new migration, `agent/shopper.py`, `orchestrator/service.py` | backend restart keeps chat history, mandate link and checkout ids |
| ARCH-09 | `prepare_checkout` consolidated tool | P1 | M | `agent/shopper.py` | reserve + checkout in one call; OUT_OF_STOCK path audited as before; step count per happy path drops by 1 |
| ARCH-10 | Summarization compaction | P1 | M | `agent/shopper.py`, `agent/llm.py` | at the threshold, old turns collapse into a summary; mandate and checkout ids survive via the state block |
| ARCH-11 | Georgian A/B prompt eval (20 prompts) | P1 | S | `tests/scenarios/` | report comparing Georgian-only vs English-instructions prompt on tool-call correctness |
| ARCH-12 | SSE event stream for steps and text | P2 | M | `main.py`, `agent/shopper.py`, frontend chat | steps and text arrive without polling; reduced-motion unaffected |
| ARCH-13 | `user_preferences` table + `remember_preference` tool | P2 | M | migration, `agent/shopper.py` | stored only on explicit user statement; viewable and deletable; allowlisted keys |
| ARCH-14 | Mem0/Letta evaluation | P2 | L | none yet | written trade-off note after ARCH-13 proves insufficient |

## Sources

- Anthropic, Building effective agents: https://www.anthropic.com/engineering/building-effective-agents
- Anthropic, Effective context engineering for AI agents: https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- Anthropic, Writing tools for agents: https://www.anthropic.com/engineering/writing-tools-for-agents
- Claude prompt caching docs: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- Gemini context caching (implicit vs explicit): https://aistudio.google.com/docs/caching
- Gemini thinking: https://aistudio.google.com/docs/thinking
- Mem0 vs Letta comparison (Vectorize, vendor blog): https://vectorize.io/articles/mem0-vs-letta
- Letta forum comparison: https://forum.letta.com/t/agent-memory-letta-vs-mem0-vs-zep-vs-cognee/88
- GeoLogicQA, Georgian logical reasoning benchmark: https://aclanthology.org/2025.lowresnlp-1.13/
- Georgian split-ergative syntactic evaluation and multilingual results: https://arxiv.org/html/2602.10661v1 and https://www.arxiv.org/pdf/2602.10661
- Not fetched (unverified): Google Gemini function-calling docs, OpenAI Agents guide, Liu et al. "Lost in the Middle".
