# Groq as backup LLM behind Gemini

Date: 2026-12-05. Scope: backend/src/daraji_backend/agent/llm.py. Deadline: Sun 6 Dec 15:00.

## TL;DR

- Groq is OpenAI-compatible (`https://api.groq.com/openai/v1`). Use the `openai` SDK-free path: plain `httpx` (already a dependency) or the official `groq` SDK 1.7.0 (async, retries built in). Recommendation: `groq` SDK, one new dependency, typed errors.
- Model catalog changed from what memory says. Per the Groq models page today, production chat models are `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `llama-3.3-70b-versatile`, `llama-3.1-8b-instant`. Llama 4 and Kimi are not listed. The only vision model is preview: `qwen/qwen3.8-27b` (max 3 images, strict json_schema, tool use).
- Recommended: chat/tool loop `openai/gpt-oss-120b` (best tool reliability, strict schemas), fallback to `llama-3.3-70b-versatile` if parallel tools needed; vision `qwen/qwen3.8-27b` (preview, flag it); classifier `openai/gpt-oss-20b` strict json_schema.
- Free tier is tight: gpt-oss is 30 RPM, 1K RPD, 8K TPM, 200K TPD. The Shopper system prompt plus tool schemas plus history can exceed 8K TPM per request. Put the Groq key on the Developer plan or accept that the backup serves short sessions only.
- Build `GroqLLM` (same `chat` / `json_from_images` interface) plus `FallbackLLM(primary, backup)` with a circuit breaker and an `answered_by` marker that the Shopper writes to the audit log. The history is Anthropic-shaped, so conversion to OpenAI messages is local and ignores `GeminiContent.raw`.
- Never fall back on policy-relevant ambiguity: invalid tool args are the agent's problem, not a transport failure. The Policy engine does not depend on which LLM answered, so the core invariant holds.
- Georgian quality on open models is unverified and probably worse than Gemini. Mitigate with code-owned Georgian strings, short replies, and an on-screen "backup model" badge.
- Demo: `LLM_FORCE_FALLBACK=1` (or `LLM_FAULT_INJECT=429`) flips live; show the audit line `llm_provider=groq`.

## 1. Groq API today

Findings
- Base URL for OpenAI clients: `https://api.groq.com/openai/v1`, key as `Authorization: Bearer <GROQ_API_KEY>` (https://console.groq.com/docs/openai). Unsupported: `logprobs`, `logit_bias`, `top_logprobs`, `messages[].name` (400), `n` must be 1, temperature 0 becomes 1e-8.
- Native SDK: PyPI `groq` 1.7.0, released 2026-08-26, Python >= 3.10, sync and async clients on httpx, automatic retries (https://pypi.org/project/groq/). Our project is Python 3.11, fine.
- Errors (https://console.groq.com/docs/errors): 413 request body too large, 429 too many requests, 5xx server error (not billed). Custom 498 for the Flex tier capacity. Rate limit headers: `x-ratelimit-limit-requests` (RPD), `x-ratelimit-limit-tokens` (TPM), `x-ratelimit-remaining-*`, `retry-after` in seconds only on 429 (https://console.groq.com/docs/rate-limits).
- `tool_use_failed` and `json_validate_failed` error codes were not found on the errors page (unverified). Handle generically: a 400 whose body mentions either string.

DARAJI gap: llm.py has only Anthropic and Gemini; `config.LLM_PROVIDER` Literal has no groq; `LLMError` carries only a Georgian message, with no machine-readable `retryable` flag.

Recommendation (P0, S): add `groq>=1.7.0` to pyproject, and extend `LLMError`:

```python
class LLMError(Exception):
    def __init__(self, msg: str, *, retryable: bool = False, kind: str = "error"):
        super().__init__(msg)
        self.retryable = retryable   # True: 429/5xx/timeout/refusal -> backup may answer
        self.kind = kind             # "rate_limit" | "server" | "timeout" | "refusal" | "auth" | "bad_request" | "error"
```

Then set `retryable=True` in `GeminiLLM._generate` for 429 (after its own retries), 5xx, OSError/Timeout, and in `_candidate` for refusals. 401/403 and `invalid JSON` stay non-retryable except that invalid JSON from the primary vision call is retried once by the Inspector already.

## 2. Models

Source: https://console.groq.com/docs/models, /vision, /structured-outputs, /tool-use (fetched 2026-12-05; the pages are summaries by a fetch tool, re-open them before relying on exact numbers).

| Model ID | Status | Context | Max out | Tools | Vision | Strict json_schema |
|---|---|---|---|---|---|---|
| openai/gpt-oss-120b | production | 131,072 | 65,536 | yes, no parallel | no | yes |
| openai/gpt-oss-20b | production | 131,072 | 65,536 | yes, no parallel | no | yes |
| llama-3.3-70b-versatile | production | 131,072 | 32,768 | yes, parallel | no | no (json_object only) |
| llama-3.1-8b-instant | production | 131,072 | 131,072 | yes, parallel | no | no (json_object only) |
| qwen/qwen3.8-27b | preview | 131,072 | 16,384 | yes, parallel | yes, max 3 images | yes |
| meta-models/muse-spark-open | preview (limited) | 131,072 | 131,072 | yes, parallel | yes, max 5 images | yes |
| minimaxai/minimax-m2.7 | preview | 196,608 | 131,072 | yes, parallel | no | not listed |
| openai/gpt-oss-safeguard-20b | preview | 131,072 | 65,536 | yes, no parallel | no | best-effort only |

Notes
- Not on the current list (unverified whether removed or just not shown): Llama 4 Scout/Maverick, Kimi K2. Do not hard-code them.
- Vision: images by URL or `data:image/jpeg;base64,...`; request with an image URL max 20 MB; each image counts as 2048 input tokens (qwen3.8). The base64 per-image size limit was not on the fetched page (unverified; the old documented limit was 4 MB, check before relying).
- Structured outputs: `response_format={"type":"json_schema","json_schema":{"name":..., "strict":true,"schema":...}}`; `json_object` works on all models. Strict mode needs `additionalProperties: false` and all fields required, which our `CLASSIFIER_SCHEMA` already satisfies. The Inspector schema must be checked the same way (unverified).
- Tool results: `{"role":"tool","tool_call_id":...,"content":"<string>"}`; id must match the assistant `tool_calls[].id`.
- gpt-oss lacks parallel tool use: the Shopper loop already handles one or many `tool_use` blocks, so fine.

Recommended mapping
- Shopper chat/tool loop: `GROQ_MODEL=openai/gpt-oss-120b`. Reason: production status, strict-capable, reasoning helps with 12-step loops. Alternative `llama-3.3-70b-versatile` if gpt-oss emits malformed tool calls in testing.
- Inspector (vision): `GROQ_VISION_MODEL=qwen/qwen3.8-27b`. Preview, so the README must say so. Limit images to 3 (our flow sends 1-2 photos plus reference; cap at 3).
- Classifier: `openai/gpt-oss-20b` strict schema (cheap, text-only). Route by passing `model=` into `make_llm` as the code already supports.

## 3. Georgian quality

- No direct measurement of gpt-oss, Llama 3.x or Qwen3.8 on Georgian conversational quality was found. Related evidence: Georgian is a low-resource language (GeoLogicQA reasoning benchmark was created because of this gap, https://aclanthology.org/2025.lowresnlp-1.13/); Qwen3 reports broad multilingual coverage but Georgian is not singled out (https://arxiv.org/pdf/2505.09388, unverified for Georgian); one Georgian retrieval test showed Qwen3 embeddings far behind BGE-M3 (https://huggingface.co/EchoesML/bge-m3-georgian-literary), not a chat result.
- Assume: understanding of Georgian user input is adequate, generation is grammatically weaker and more likely to mix scripts (unverified).

Mitigation (P0, S, prompt-only)
1. Keep every fixed user-facing Georgian string in code (`reasons_ka`, `findings_ka`, error messages), never model-generated. This is already the architecture.
2. For the backup, append a line to the system prompt: reply in at most 2 short sentences, no formatting; the UI renders structured data itself.
3. UI badge: show "backup model" when the audit entry says `groq`, so judges know a degraded-language mode is intentional.
4. Inspector findings are JSON with `findings_ka`; for Groq, request English enum fields (verdict, severity) and render Georgian from a code table where possible.
5. Run a 5-prompt Georgian smoke before the demo (see section 6).

## 4. Limits and the live demo

- Free plan, from https://console.groq.com/docs/rate-limits: OpenAI gpt-oss models 30 RPM, 1K RPD, 8K TPM, 200K TPD. Rows for llama-3.3-70b, llama-3.1-8b, qwen3.8-27b were not in the fetched excerpt (unverified); open https://console.groq.com/settings/limits for the account-exact numbers.
- Developer plan: higher limits, numbers not on the page (unverified).
- Fit for demo: the backup is used only during failures, so request counts are tiny (30 RPM is ample). The risk is TPM: 8K tokens per minute. DARAJI's Shopper sends system prompt + 8-10 tool schemas + history every step; a 12-step loop can exceed 8K tokens in a single request, which yields 413 or 429. Check `len(json.dumps(tools)) / 4` before the demo. Mitigations: slim tool descriptions for the backup, `max_tokens` 1024, cap history to the last N messages for Groq, or enable the Developer plan (card, small pay-as-you-go) for demo day.
- Images: qwen3.8 max 3 images, each 2048 tokens, so a 2-photo inspection costs about 4.1K tokens, half of the free TPM.

## 5. Design inside llm.py

### 5.1 Config (P0, S)

```python
# config.py
LLM_PROVIDER: Literal["gemini", "anthropic", "mock"] = "gemini"
LLM_FALLBACK_PROVIDER: Literal["", "groq"] = ""        # empty = no backup
GROQ_API_KEY: str = ""
GROQ_MODEL: str = ""             # empty -> openai/gpt-oss-120b
GROQ_VISION_MODEL: str = ""      # empty -> qwen/qwen3.8-27b
GROQ_CLASSIFIER_MODEL: str = ""  # empty -> openai/gpt-oss-20b
LLM_BREAKER_FAILURES: int = 3
LLM_BREAKER_COOLDOWN_S: float = 60.0
LLM_FORCE_FALLBACK: bool = False  # demo: skip the primary
LLM_FAULT_INJECT: str = ""        # "", "429", "503", "timeout" (demo and tests only)
```

`.env.example` additions (same commit, no values):

```
# --- LLM backup (used only when the primary fails: 429, 5xx, timeout, refusal)
LLM_FALLBACK_PROVIDER=
GROQ_API_KEY=
GROQ_MODEL=
GROQ_VISION_MODEL=
LLM_FORCE_FALLBACK=false
LLM_FAULT_INJECT=
```

Secrets rules: the key is read only through `Settings` (pydantic-settings, `.env.local`), passed to the SDK constructor, never logged, never in the audit payload; `repr(exc)` of Groq errors does not include the key, but truncate error text to 300 chars like shopper.py does. Do not reuse `LLM_API_KEY` for Groq, mirroring the existing "never send another provider's key" comment.

### 5.2 GroqLLM (P0, M)

Conversion of Anthropic-shaped history to OpenAI messages. `GeminiContent.raw` is ignored: the blocks inside the list are plain `SimpleNamespace` blocks (type text/tool_use), enough to rebuild. Thought signatures are Gemini-only; a Gemini turn replayed to Groq just becomes plain `tool_calls`, which is valid for Groq.

```python
class GroqLLM:
    DEFAULT_MODEL = "openai/gpt-oss-120b"

    def __init__(self, model=None, api_key=None, temperature=None, timeout=30.0):
        self.model = model or self.DEFAULT_MODEL
        self._api_key, self.temperature, self.timeout = api_key, temperature, timeout
        self._client = None
        self.provider = "groq"

    @property
    def client(self):
        if self._client is None:
            if not self._api_key:
                raise LLMError(NO_KEY_KA, kind="auth")
            import groq
            self._client = groq.AsyncGroq(api_key=self._api_key, timeout=self.timeout, max_retries=1)
        return self._client

    @staticmethod
    def to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
        out = [{"role": "system", "content": system}]
        for m in messages:
            c = m["content"]
            if isinstance(c, str):
                out.append({"role": m["role"], "content": c})
                continue
            if m["role"] == "assistant":
                text = "\n".join(_get(b, "text") for b in c if _get(b, "type") == "text" and _get(b, "text"))
                calls = [
                    {"id": _get(b, "id"), "type": "function",
                     "function": {"name": _get(b, "name"), "arguments": json.dumps(_get(b, "input") or {}, ensure_ascii=False)}}
                    for b in c if _get(b, "type") == "tool_use"
                ]
                msg = {"role": "assistant", "content": text or None}
                if calls:
                    msg["tool_calls"] = calls
                out.append(msg)
            else:
                for b in c:
                    if _get(b, "type") == "tool_result":
                        raw = _get(b, "content")
                        body = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
                        if _get(b, "is_error"):
                            body = json.dumps({"error": body}, ensure_ascii=False)
                        out.append({"role": "tool", "tool_call_id": _get(b, "tool_use_id"), "content": body})
                    elif _get(b, "type") == "text":
                        out.append({"role": "user", "content": _get(b, "text")})
        return out

    @staticmethod
    def to_openai_tools(tools):
        return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                 "parameters": t["input_schema"]}} for t in tools]

    @staticmethod
    def from_openai(resp) -> SimpleNamespace:
        choice = resp.choices[0]
        msg = choice.message
        blocks = []
        if msg.content:
            blocks.append(SimpleNamespace(type="text", text=msg.content))
        for tc in msg.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError as exc:
                raise LLMError(f"invalid tool args: {exc}", kind="bad_request") from exc  # not retryable
            blocks.append(SimpleNamespace(type="tool_use", id=tc.id, name=tc.function.name, input=args))
        if choice.finish_reason == "content_filter":
            raise LLMError("მოდელმა მოთხოვნაზე უარი თქვა", retryable=True, kind="refusal")
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else (
            "max_tokens" if choice.finish_reason == "length" else "end_turn")
        return SimpleNamespace(content=blocks, stop_reason=stop)

    def _map_error(self, exc) -> LLMError:
        import groq
        if isinstance(exc, groq.RateLimitError):
            return LLMError("LLM-ის ლიმიტი ამოიწურა, სცადე რამდენიმე წამში", retryable=True, kind="rate_limit")
        if isinstance(exc, groq.APITimeoutError):
            return LLMError("LLM-თან კავშირი ვერ დამყარდა", retryable=True, kind="timeout")
        if isinstance(exc, groq.APIConnectionError):
            return LLMError("LLM-თან კავშირი ვერ დამყარდა", retryable=True, kind="timeout")
        if isinstance(exc, groq.APIStatusError):
            if exc.status_code in (401, 403):
                return LLMError(f"LLM-ის გასაღები არ მუშაობს ({exc.status_code})", kind="auth")
            return LLMError(f"LLM API {exc.status_code}: {str(exc.message)[:300]}",
                            retryable=exc.status_code >= 500, kind="server" if exc.status_code >= 500 else "bad_request")
        return LLMError(str(exc)[:300])

    async def chat(self, *, system, messages, tools, max_tokens=16000):
        import groq
        try:
            resp = await self.client.chat.completions.create(
                model=self.model, messages=self.to_openai_messages(system + BACKUP_STYLE, messages),
                tools=self.to_openai_tools(tools) or groq.NOT_GIVEN, max_tokens=min(max_tokens, 4096))
        except groq.GroqError as exc:
            raise self._map_error(exc) from exc
        return self.from_openai(resp)

    async def json_from_images(self, *, system, prompt, images, schema, max_tokens=4000, effort="medium"):
        import groq
        content = [{"type": "image_url", "image_url": {"url": f"data:{mt};base64,{base64.b64encode(d).decode()}"}}
                   for d, mt in images[:3]]
        content.append({"type": "text", "text": prompt})
        try:
            resp = await self.client.chat.completions.create(
                model=self.model, temperature=self.temperature or 0.01,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
                response_format={"type": "json_schema",
                                 "json_schema": {"name": "result", "strict": True, "schema": schema}},
                max_tokens=max_tokens)
        except groq.GroqError as exc:
            raise self._map_error(exc) from exc
        try:
            return json.loads(resp.choices[0].message.content or "")
        except json.JSONDecodeError as exc:
            raise LLMError(f"invalid JSON: {exc}") from exc
```

Details to verify by test, not memory: `groq.NOT_GIVEN` exists in the SDK (it follows the Stainless pattern, unverified); gpt-oss may need `reasoning_effort` instead of `temperature` (unverified); for the vision call, `GroqLLM` must be built with the vision model (`make_llm(model=s.GROQ_VISION_MODEL)`), since the Inspector uses its own LLM instance (inspector.py:41-51, shopper.py:183).

`BACKUP_STYLE` = `"\n\nReply in at most two short sentences. Plain text."`

### 5.3 FallbackLLM with circuit breaker (P0, M)

Rules
- Falls back only if `exc.retryable` is True: rate_limit (after Gemini's own 3 retries; consider lowering retries for the pair so a 429 does not wait 20 s, see below), server, timeout, refusal.
- Does not fall back for: auth errors on the primary (config bug, but log it loudly), invalid tool args, invalid JSON from the primary (Inspector's own retry handles it), `bad_request`.
- Session consistency: the history is provider-neutral Anthropic-shaped blocks. Per step the wrapper may switch provider; conversion happens fresh from the blocks each call, so history is never corrupted. Cost of a switch mid-loop: the Gemini turn's `raw` (thought signatures) is simply not used by Groq; if the next step goes back to Gemini, `to_gemini_contents` uses `content.raw` for Gemini-origin turns and rebuilds plain `function_call` parts for Groq-origin turns. Gemini 3 may reject a rebuilt function-call turn without a signature (unverified): to be safe, once a session has used the backup, pin that session to the backup until the user turn ends (`sticky_until_idle`), and let the breaker send the next new session to Gemini again.
- Lowering primary latency: when a backup exists, build the primary with `retries=1` (Gemini retry delay can be up to 20 s on a free-tier 429, which blows the demo). `make_llm` passes `retries=1` if `LLM_FALLBACK_PROVIDER` is set.

```python
class FallbackLLM:
    def __init__(self, primary, backup, *, failures=3, cooldown=60.0, force=False, fault=None, clock=time.monotonic):
        self.primary, self.backup = primary, backup
        self.failures, self.cooldown, self.force, self.fault, self.clock = failures, cooldown, force, fault, clock
        self._fails = 0
        self._open_until = 0.0
        self.last_provider = ""          # "gemini" | "groq", read by the Shopper/Inspector for the audit
        self.model = primary.model

    def _primary_allowed(self) -> bool:
        return not self.force and self.clock() >= self._open_until

    def _record(self, ok: bool):
        if ok:
            self._fails = 0
            return
        self._fails += 1
        if self._fails >= self.failures:
            self._open_until = self.clock() + self.cooldown   # half-open after cooldown: one probe
            self._fails = self.failures - 1                   # a single new failure re-opens

    async def _call(self, name: str, **kw):
        if self._primary_allowed():
            try:
                if self.fault:
                    raise self.fault_error()                  # demo/test fault injection
                out = await getattr(self.primary, name)(**kw)
                self._record(True); self.last_provider = self.primary.provider
                return out
            except LLMError as exc:
                self._record(False)
                if not exc.retryable:
                    raise
        out = await getattr(self.backup, name)(**kw)
        self.last_provider = self.backup.provider
        return out

    async def chat(self, **kw): return await self._call("chat", **kw)
    async def json_from_images(self, **kw): return await self._call("json_from_images", **kw)
```

Add `provider = "gemini"` / `"anthropic"` class attributes. Concurrency: `last_provider` as a shared attribute races between sessions; return the provider on the response instead: set `response.provider = name` on the SimpleNamespace in `chat`, and for `json_from_images` (returns dict) store it in a `contextvars.ContextVar` that the caller reads right after the await. Simpler for 24 hours: the ContextVar for both.

`make_llm` wiring:

```python
def make_llm(s=settings, model=None):
    primary = _make_one(s.LLM_PROVIDER, s, model)
    if s.LLM_FALLBACK_PROVIDER == "groq" and s.GROQ_API_KEY and s.LLM_PROVIDER != "mock":
        backup = GroqLLM(model=_groq_model(s, model), api_key=s.GROQ_API_KEY, temperature=s.LLM_TEMPERATURE)
        return FallbackLLM(primary, backup, failures=s.LLM_BREAKER_FAILURES, cooldown=s.LLM_BREAKER_COOLDOWN_S,
                           force=s.LLM_FORCE_FALLBACK, fault=s.LLM_FAULT_INJECT or None)
    return primary
```

Model choice: vision callers pass `model=s.llm_vision_model` (a Gemini id); `_groq_model` must map that to `GROQ_VISION_MODEL`. Add a `kind` argument: `make_llm(kind="chat"|"vision"|"classifier")` is cleaner than a model string. The existing callers (check main wiring, not read here) need a one-line change.

### 5.4 Audit: which provider answered (P0, S)

shopper.py already appends audit events (lines 229, 249, 294, 360). Add after each successful `chat`: `self.service.audit.append(None, "shopper", "llm_call", {"session": sid, "provider": p, "model": m, "fallback": p != primary_name})`. To avoid noise only write on a change of provider or every fallback answer (a hash-chain row per call is acceptable but bloats the log). For the Inspector, include `provider` and `model` in the verdict audit payload. Never include keys, prompts or photo bytes. The UI audit view then shows the badge for free.

### 5.5 Error text when both fail

If the backup also raises, raise the backup's error (with `from primary_exc` chained). Shopper already catches `LLMError` and keeps history clean (shopper.py:215-216), so the existing polite-answer path still applies.

## 6. Testing

Style: existing tests use fake clients (`NS(aio=NS(models=FakeModels(...)))`) with no network (tests/test_llm_gemini.py). Same here.

Tests (P0, M), file `backend/tests/test_llm_groq.py`:
1. `test_to_openai_messages_tool_roundtrip`: history with text, `tool_use`, `tool_result` (including `is_error` and a Georgian string) maps to `assistant.tool_calls` plus `role: tool` with the same id; a `GeminiContent` with `.raw` set converts identically (raw ignored).
2. `test_from_openai_text_and_tool_calls`: SimpleNamespace response with `tool_calls` -> `stop_reason == "tool_use"`; invalid arguments JSON -> `LLMError(kind="bad_request", retryable=False)`.
3. `test_groq_error_mapping`: build `groq.RateLimitError` / `InternalServerError` via the SDK with a fake `httpx.Response` (pattern from the SDK tests, verify constructor signature) -> retryable flags.
4. `test_vision_strict_schema_request`: fake client records `response_format` strict true and 3-image cap.
5. Fault injection, the key demo test:

```python
async def test_primary_429_falls_back_and_audit_says_groq(h):
    primary = FakePrimary(raises=LLMError("limit", retryable=True, kind="rate_limit"))
    backup = FakeBackup(reply="გამარჯობა")           # provider = "groq"
    llm = FallbackLLM(primary, backup)
    out = await Shopper(h.service, llm).chat("s", "hi")
    assert out["reply"] == "გამარჯობა"
    ev = [e for e in h.service.audit.entries() if e.event == "llm_call"]
    assert ev[-1].payload["provider"] == "groq"
```
6. `test_non_retryable_does_not_fall_back` (auth error and invalid tool args propagate, backup never called).
7. `test_breaker_opens_after_n_failures_and_half_opens`: injectable `clock`; after 3 failures the primary is not called for the cooldown, after it one probe goes through.
8. `test_force_fallback_skips_primary`.
9. Existing test `LLM_PROVIDER` Literal and `make_llm`: with `LLM_FALLBACK_PROVIDER=groq` and a key returns `FallbackLLM`; without a key returns the bare primary.
10. Live smoke, optional: `@pytest.mark.llm` skipped unless `GROQ_API_KEY`; register the marker in `[tool.pytest.ini_options] markers = ["llm: live LLM call, needs keys"]` and one tool-call round trip plus one Georgian prompt (assert non-empty, contains Georgian letters).

`scripts/check_llm.py` already exists (4.2K, not edited here); extend it with `--provider groq` and `--force-fallback` flags to print provider, model, latency, and tool-call round trip. Output only status, never the key.

## 7. Demo-day runbook

Before (Saturday evening)
1. Put `GROQ_API_KEY` in `backend/.env.local` only (public repo; confirm `git check-ignore backend/.env.local`). Set `LLM_FALLBACK_PROVIDER=groq`.
2. Run `uv run python scripts/check_llm.py --provider groq`, then the live smoke test, then a full Shopper run with `LLM_FORCE_FALLBACK=true` including an Inspector photo (vision on qwen3.8, preview, may change, so rehearse).
3. Record a clean run on Gemini as the primary video; do the resilience clip separately.
4. Check the TPM math from section 4; if a Shopper step fails with 413 or 429 on Groq, slim tools or enable the Developer plan.

Showing it live (30 seconds)
- Say: "Gemini is our primary model. Providers fail, so we have a backup, and the backup changes nothing about safety: the model never moves money, the deterministic Policy engine does."
- Flip `LLM_FAULT_INJECT=429` (restart, or an admin-only toggle; a restart takes 2 s with `fastapi dev`), ask the agent for a product, point at the audit log row `llm_call provider=groq` and the "backup model" badge, then at the Policy panel still showing P1-P10.
- Then unset the flag, wait for the breaker cooldown (60 s) or restart, and show the next call back on `gemini`.
- Honest caveats to say if asked: Groq backup is open-weight models (gpt-oss, Qwen), Georgian replies may be plainer, fixed Georgian text comes from code; Groq vision model is preview.

What not to do: do not expose the fault toggle as an unauthenticated HTTP endpoint on a public deploy; env var only. Do not put the Groq key in the video, terminal scrollback or screenshots.

## Recommended task list

| ID | Title | Priority | Effort | Files | Acceptance criteria |
|---|---|---|---|---|---|
| GROQ-01 | Extend LLMError with retryable/kind; tag Gemini errors | P0 | S | agent/llm.py, tests/test_llm_gemini.py | 429 (after retries), 5xx, timeout, refusal give `retryable=True`; 401/403 and invalid JSON do not; existing tests pass |
| GROQ-02 | Config vars + .env.example | P0 | S | config.py, .env.example | New vars load from `.env.local`; empty means disabled; no key value in repo |
| GROQ-03 | GroqLLM (chat + json_from_images + conversion) | P0 | M | agent/llm.py, pyproject.toml (`groq>=1.7.0`) | Tool round trip works with a fake client; strict json_schema request; 3-image cap; error map tests green |
| GROQ-04 | FallbackLLM + circuit breaker + make_llm wiring | P0 | M | agent/llm.py, orchestrator wiring where `make_llm` is called | Retryable primary error -> backup answers; non-retryable propagates; breaker opens after N and probes after cooldown; primary built with retries=1 when backup set |
| GROQ-05 | Audit record of answering provider | P0 | S | agent/shopper.py, agent/inspector.py | Audit entry has provider+model, no secrets; hash chain unchanged in form |
| GROQ-06 | Fault injection and force-fallback flags | P0 | S | agent/llm.py, config.py | `LLM_FAULT_INJECT=429` and `LLM_FORCE_FALLBACK=true` route to Groq; not reachable via HTTP |
| GROQ-07 | Unit and fault-injection tests | P0 | M | tests/test_llm_groq.py | Tests 1-9 above pass offline; ruff clean |
| GROQ-08 | Live smoke test + scripts/check_llm.py groq mode | P0 | S | tests/test_llm_groq.py, pyproject.toml markers, scripts/check_llm.py | Skipped without `GROQ_API_KEY`; with a key passes tool call + Georgian prompt |
| GROQ-09 | Inspector rehearsal on qwen/qwen3.8-27b, schema strictness check | P0 | S | agent/inspector.py schema, docs note | Inspector schema accepted by strict mode (`additionalProperties:false`, all required) or switched to `strict:false`; one real photo verdict returned |
| GROQ-10 | Token budget trim for the backup (history cap, slim tools) | P1 | M | agent/shopper.py, agent/llm.py | A 12-step loop stays under the account TPM or is truncated without breaking tool pairing |
| GROQ-11 | Frontend "backup model" badge from audit | P1 | S | frontend audit/chat components, i18n ka/en | Badge shown when provider is groq; keys in both languages |
| GROQ-12 | Session pinning after switch mid-loop | P1 | S | agent/llm.py, agent/shopper.py | A session that used the backup stays on it until the turn ends; test with Gemini `raw` history |
| GROQ-13 | README: real vs mock, models, preview caveat | P1 | S | README.md | States Gemini primary, Groq backup, Qwen vision is preview |
| GROQ-14 | Georgian quality eval (20 prompts, Gemini vs Groq) | P2 | M | scripts/ | Table of failures, decision on prompt tweaks |

## Sources

- Groq models: https://console.groq.com/docs/models
- Groq rate limits: https://console.groq.com/docs/rate-limits
- Groq vision: https://console.groq.com/docs/vision
- Groq structured outputs: https://console.groq.com/docs/structured-outputs
- Groq tool use: https://console.groq.com/docs/tool-use
- Groq errors: https://console.groq.com/docs/errors
- Groq OpenAI compatibility: https://console.groq.com/docs/openai
- Groq Python SDK: https://pypi.org/project/groq/
- GeoLogicQA (Georgian benchmark): https://aclanthology.org/2025.lowresnlp-1.13/
- Qwen3 technical report: https://arxiv.org/pdf/2505.09388
- Georgian retrieval comparison: https://huggingface.co/EchoesML/bge-m3-georgian-literary
- Code read: backend/src/daraji_backend/agent/llm.py, config.py, agent/shopper.py (lines 183-250), agent/inspector.py (41-51), tests/test_llm_gemini.py, tests/test_llm_errors.py, pyproject.toml, .env.example
