"""AI-55: optional OpenTelemetry export, one GenAI span per LLM call. Off by default.

Enabled only when OTEL_EXPORTER_OTLP_ENDPOINT is set (settings or environment, e.g. http://localhost:4318 for a
local Jaeger or Phoenix). Then agent/usage.meter() hands every llm_calls row to record_llm_span(), which emits
one span named "chat <model>" with start/end derived from the measured latency.

Spans carry counts, model names, ids and hashes only. Never prompts, completions, tool arguments, photos or keys:
the opt-in content attributes (gen_ai.input.messages, gen_ai.output.messages, system instructions) are not set.

Packages: opentelemetry-sdk and opentelemetry-exporter-otlp-proto-http come with fastapi[standard] (uv.lock),
so no extra dependency. They are imported lazily: with tracing off nothing from opentelemetry is imported here.
If they are missing, init_tracing() logs one warning and tracing stays off.

GenAI semantic conventions are still "Development" and names move (gen_ai.system was replaced by
gen_ai.provider.name). Checked against opentelemetry-semantic-conventions 0.67b1 (2026-12-06); both the old
and the new provider attribute are set so either backend version groups the spans.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger("daraji.observability")

SEMCONV_VERSION = "0.67b1"
Recorder = Callable[[dict[str, Any]], None]

_recorder: Recorder | None = None
_provider: Any = None
_initialized = False


def row_to_attributes(row: dict[str, Any]) -> dict[str, Any]:
    """llm_calls row -> span attributes. None values are dropped. Pure: no SDK needed."""
    # every DARAJI call is chat-style generation (tool loop, Inspector JSON, classifier JSON)
    attrs: dict[str, Any] = {
        "gen_ai.operation.name": "chat",
        "gen_ai.system": row.get("provider"),
        "gen_ai.provider.name": row.get("provider"),
        "gen_ai.request.model": row.get("model"),
        "gen_ai.usage.input_tokens": row.get("tokens_in"),
        "gen_ai.usage.output_tokens": row.get("tokens_out"),
        "gen_ai.response.finish_reasons": [row["finish_reason"]] if row.get("finish_reason") else None,
        "daraji.purpose": row.get("purpose"),
        "daraji.kind": row.get("kind"),
        "daraji.prompt_sha": row.get("prompt_sha"),
        "daraji.session_id": row.get("session_id"),
        "daraji.order_id": row.get("order_id"),
        "daraji.tokens_cached": row.get("tokens_cached"),
        "daraji.tokens_thought": row.get("tokens_thought"),
        "daraji.fallback": row.get("fallback"),
        "daraji.cost_usd": row.get("cost_usd"),
        "daraji.latency_ms": row.get("latency_ms"),
    }
    if row.get("ok") is False:
        attrs["error.type"] = row.get("error_kind") or "error"
    return {k: v for k, v in attrs.items() if v is not None}


def span_name(row: dict[str, Any]) -> str:
    return f"chat {row.get('model') or 'unknown'}"


def make_recorder(processor: Any = None, service_name: str = "daraji-backend") -> Recorder:
    """A recorder on its own TracerProvider (the global provider is left alone). Needs the OTel SDK."""
    global _provider
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.trace import SpanKind, Status, StatusCode

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    if processor is not None:
        provider.add_span_processor(processor)
    _provider = provider
    tracer = provider.get_tracer("daraji.llm", SEMCONV_VERSION)

    def record(row: dict[str, Any]) -> None:
        end = time.time_ns()
        start = end - int(row.get("latency_ms") or 0) * 1_000_000
        span = tracer.start_span(
            span_name(row), kind=SpanKind.CLIENT, start_time=start, attributes=row_to_attributes(row)
        )
        if row.get("ok") is False:
            span.set_status(Status(StatusCode.ERROR, str(row.get("error_kind") or "error")))
        span.end(end_time=end)

    return record


def traces_url(endpoint: str) -> str:
    """OTLP/HTTP: an endpoint given in code is used as-is, so append the signal path like the env var would."""
    endpoint = endpoint.rstrip("/")
    return endpoint if endpoint.endswith("/v1/traces") else endpoint + "/v1/traces"


def init_tracing(s: Any = None) -> Recorder | None:
    """Recorder when OTEL_EXPORTER_OTLP_ENDPOINT is set and the SDK imports, else None (nothing imported)."""
    global _recorder, _initialized
    if s is None:
        from daraji_backend.config import settings as s
    _initialized = True
    endpoint = getattr(s, "OTEL_EXPORTER_OTLP_ENDPOINT", "")
    if not endpoint:
        _recorder = None
        return None
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        log.warning("OTEL_EXPORTER_OTLP_ENDPOINT is set but the OpenTelemetry SDK is not installed; tracing off")
        _recorder = None
        return None
    processor = BatchSpanProcessor(OTLPSpanExporter(endpoint=traces_url(endpoint)))
    _recorder = make_recorder(processor, getattr(s, "OTEL_SERVICE_NAME", "daraji-backend"))
    log.info("OpenTelemetry GenAI spans -> %s", traces_url(endpoint))
    return _recorder


def set_recorder(recorder: Recorder | None) -> None:
    """Tests and explicit wiring: replace the recorder (None = off) without reading settings."""
    global _recorder, _initialized
    _recorder, _initialized = recorder, True


def record_llm_span(row: dict[str, Any]) -> None:
    """Called by usage.meter() for every LLM call. Initializes from settings on first use. Never raises."""
    if not _initialized:
        try:
            init_tracing()
        except Exception as exc:  # noqa: BLE001
            log.warning("tracing init failed: %s", type(exc).__name__)
    if _recorder is None:
        return
    try:
        _recorder(row)
    except Exception as exc:  # noqa: BLE001
        log.warning("LLM span not recorded: %s", type(exc).__name__)


def shutdown_tracing() -> None:
    """Flush pending spans (call from the app's shutdown if wired)."""
    if _provider is not None:
        _provider.shutdown()
