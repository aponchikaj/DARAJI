# AI-55 Optional OpenTelemetry GenAI export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Emit one OpenTelemetry span per LLM call with `gen_ai.*` attributes so Langfuse, Phoenix or Jaeger can show traces later, off by default, with no prompt content.

**Architecture:** Do not instrument each provider again. AI-49 already produces one dict per provider call and passes it to a module-level usage sink in `agent/llm.py` (`set_usage_sink`). This task adds `backend/src/daraji_backend/observability.py` with `init_tracing(settings) -> Callable | None` that builds a `TracerProvider` plus an OTLP/HTTP exporter and returns a function `record_span(row)`; `orchestrator/app.py:build_service` composes sinks: `db.add_llm_call` and (only when enabled) `record_span`. A span is created after the call with explicit `start_time`/`end_time` computed from `latency_ms` (`end = now`, `start = end - latency`). `llm.py` gains only a tiny `add_usage_sink` multiplexer (list of sinks, each wrapped in try/except). The OpenTelemetry packages live in an optional dependency group and are imported lazily, so a default install and default tests never need them.

**Tech Stack:** `opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http` (verify exact distribution names with `uv add --optional otel ...` and `uv pip show`), `InMemorySpanExporter` for tests (module `opentelemetry.sdk.trace.export.in_memory_span_exporter`; verify the import after install).

**Spec:** TASKS.md AI-55 (depends AI-49); `04-evals-observability-and-vision.md` OBS-04 and section 3; OTel GenAI semantic conventions https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-spans/.

## Global Constraints

- Off by default (`OTEL_ENABLED=false`); with it off, importing `observability.py` must not import `opentelemetry` and `llm.py` behavior is unchanged.
- Never export prompts, completions, tool arguments, photos or keys. Do not set the opt-in content attributes (`gen_ai.input.messages`, `gen_ai.output.messages`, system instructions). Only ids, counts, model names, finish reasons, hashes.
- The GenAI semconv is still in Development: attribute names have changed between versions (for example `gen_ai.system` became `gen_ai.provider.name`). Pin the semconv version in a constant and a code comment, and check the names on the spec page on the day.
- LLM never moves money; this is read-only telemetry. No `contracts.py`, `settlement.py`, or schema change. A tracing failure must never fail an LLM call (sink wrappers swallow exceptions).
- No secrets in config files: exporter endpoint/headers come from standard `OTEL_EXPORTER_OTLP_*` env vars; add them as commented examples to `backend/.env.example`.

## Interfaces

- Consumes: AI-49 row dict keys `provider, model, purpose, tokens_in, tokens_out, tokens_cached, tokens_thought, latency_ms, finish_reason, ok, error_kind, prompt_sha, session_id, order_id`.
- Produces: `observability.init_tracing(s) -> Callable[[dict], None] | None`, `observability.row_to_attributes(row) -> dict` (pure, tested without the SDK), settings `OTEL_ENABLED: bool = False`, `OTEL_SERVICE_NAME: str = "daraji-backend"`.

Attribute mapping (verify names against the spec version pinned):

| row | span attribute |
| --- | --- |
| fixed `chat` | `gen_ai.operation.name` |
| `provider` | `gen_ai.provider.name` |
| `model` | `gen_ai.request.model` |
| `tokens_in` / `tokens_out` | `gen_ai.usage.input_tokens` / `gen_ai.usage.output_tokens` |
| `finish_reason` | `gen_ai.response.finish_reasons` (list) |
| `error_kind` when not ok | `error.type`, span status ERROR |
| `purpose`, `prompt_sha`, `session_id`, `order_id` | `daraji.purpose`, `daraji.prompt_sha`, `daraji.session_id`, `daraji.order_id` (custom namespace) |

## Spec problems found

1. The spec says spans live in `llm.py`; with AI-49's sink they can live entirely in `observability.py`, which avoids a second edit of a file other agents are changing. Files list in TASKS.md is therefore `observability.py`, `config.py`, `.env.example`, `app.py`, `pyproject.toml`, plus a 5-line sink multiplexer in `llm.py`.
2. Span names and attributes are unstable, so "visible in a local collector" is the acceptance, not "conforms to semconv".

---

### Task 1: Attribute mapping (pure, no SDK)

**Files:** Create `backend/src/daraji_backend/observability.py`, `backend/tests/test_observability.py`.

- [ ] **Step 1: Failing test**

```python
from daraji_backend.observability import row_to_attributes

ROW = dict(provider="gemini", model="gemini-3.5-flash-lite", purpose="shopper", tokens_in=100, tokens_out=20, tokens_cached=5,
           tokens_thought=7, latency_ms=250, finish_reason="STOP", ok=True, error_kind=None, prompt_sha="a" * 12, session_id="s1", order_id="ORD-1")

def test_maps_usage_and_ids_without_content():
    a = row_to_attributes(ROW)
    assert a["gen_ai.operation.name"] == "chat" and a["gen_ai.provider.name"] == "gemini"
    assert a["gen_ai.usage.input_tokens"] == 100 and a["gen_ai.usage.output_tokens"] == 20
    assert a["daraji.order_id"] == "ORD-1"
    assert not any("message" in k or "prompt_text" in k for k in a)

def test_none_values_are_dropped():
    assert "gen_ai.usage.input_tokens" not in row_to_attributes(ROW | {"tokens_in": None})

def test_error_rows_carry_error_type():
    assert row_to_attributes(ROW | {"ok": False, "error_kind": "unavailable"})["error.type"] == "unavailable"
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_observability.py -q` -> FAIL (no module).
- [ ] **Step 3:** Implement `row_to_attributes` (drop `None`, map per table, `gen_ai.operation.name` = `"chat"` for all rows, `json_from_images` included, since both are chat-style generation calls; note it in a comment).
- [ ] **Step 4:** PASS; commit `git -c commit.gpgsign=false commit -m "Observability: GenAI attribute mapping for llm_calls rows"`.

### Task 2: Optional exporter and sink wiring

**Files:** Modify `backend/pyproject.toml`, `backend/src/daraji_backend/config.py`, `backend/.env.example`, `backend/src/daraji_backend/agent/llm.py`, `backend/src/daraji_backend/orchestrator/app.py`. Extend `backend/tests/test_observability.py`.

- [ ] **Step 1:** `cd backend && uv add --optional otel opentelemetry-sdk opentelemetry-exporter-otlp-proto-http` (pyproject gets `[project.optional-dependencies] otel`); `uv sync --extra otel`. Verify: `uv run python -c "from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter; print('ok')"`.
- [ ] **Step 2: Failing test** (skipped when the extra is not installed):

```python
import pytest
otel = pytest.importorskip("opentelemetry.sdk.trace")

def test_span_per_row_with_in_memory_exporter():
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from daraji_backend.observability import make_recorder
    exp = InMemorySpanExporter()
    record = make_recorder(processor=SimpleSpanProcessor(exp), service_name="t")
    record(ROW)
    (span,) = exp.get_finished_spans()
    assert span.attributes["gen_ai.usage.input_tokens"] == 100
    assert (span.end_time - span.start_time) // 1_000_000 == 250   # ns -> ms
    assert span.name == "chat gemini-3.5-flash-lite"

def test_disabled_by_default_does_not_import_otel(monkeypatch):
    import sys
    from daraji_backend.config import Settings
    from daraji_backend.observability import init_tracing
    sys.modules.pop("opentelemetry", None)
    assert init_tracing(Settings(_env_file=None)) is None
    assert "opentelemetry" not in sys.modules
```

- [ ] **Step 3:** Run -> FAIL. Implement `make_recorder(processor=None, service_name=...)` (builds `TracerProvider(resource=Resource({"service.name": ...}))`, adds the processor, returns `record(row)` that calls `tracer.start_span(name, start_time=end-lat_ns, attributes=...)` then `span.end(end_time=end)`, sets status ERROR for failed rows) and `init_tracing(s)`: returns `None` unless `s.OTEL_ENABLED`; otherwise imports lazily and uses `BatchSpanProcessor(OTLPSpanExporter())` (endpoint and headers from standard env). On `ImportError` log one warning ("install the otel extra") and return `None`.
- [ ] **Step 4:** `llm.py`: replace the single `_SINK` with `_SINKS: list`, `add_usage_sink(fn)`, `set_usage_sink(None)` clears; each call site loops with try/except. `build_service`: `set_usage_sink(None); add_usage_sink(db.add_llm_call); if (rec := init_tracing(s)): add_usage_sink(rec)`. Existing AI-49 tests stay green (`set_usage_sink(fn)` keeps working as "replace all with fn").
- [ ] **Step 5:** `Settings`: `OTEL_ENABLED: bool = False`, `OTEL_SERVICE_NAME: str = "daraji-backend"`; `.env.example`: `OTEL_ENABLED=false` plus commented `# OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318`.
- [ ] **Step 6:** `uv run ruff check . && uv run pytest -q` (without the extra, the OTel tests skip) -> PASS. Commit `git -c commit.gpgsign=false commit -m "Observability: optional OTel span export from llm_calls rows"`.

### Task 3: Local collector check

- [ ] **Step 1:** Run a collector that accepts OTLP/HTTP, e.g. `docker run --rm -p 16686:16686 -p 4318:4318 jaegertracing/all-in-one` (verify the image's OTLP env var requirement in the Jaeger docs for the tag you pull).
- [ ] **Step 2:** `cd backend && uv sync --extra otel && OTEL_ENABLED=true OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 uv run fastapi dev src/daraji_backend/main.py --port 8000`, send one chat turn, open `http://localhost:16686`, service `daraji-backend`: spans `chat <model>` with token counts appear.
- [ ] **Step 3:** Confirm no content: inspect one span's tags in the UI; none contains user text.

## Acceptance criteria

- [ ] With `OTEL_ENABLED=true` and a local collector, spans are visible with `gen_ai.*` attributes and token counts.
- [ ] With the default settings, nothing OTel is imported and the default test run needs no extra packages.
- [ ] No prompt, completion or photo content in any span attribute (test above).

## Risks

- Semconv drift: attribute names may change; the mapping is in one table and one function.
- `BatchSpanProcessor` threads can delay shutdown; flush in the FastAPI lifespan shutdown (`provider.shutdown()`), add if the collector check shows lost final spans.
- Jaeger image flags differ by major version (v1 vs v2): verify before relying on the command above.

## Owner notes

P2. Do after AI-49 is merged and demo-critical work is done. Backend only; Lazare owns, coordinate sink changes with the AI-49 implementer.
