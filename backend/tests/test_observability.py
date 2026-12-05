"""AI-55: optional OTel GenAI spans from llm_calls rows. Off by default, no content in attributes."""

from __future__ import annotations

import subprocess
import sys

import pytest

from daraji_backend import observability
from daraji_backend.agent import usage
from daraji_backend.observability import row_to_attributes, traces_url

ROW = dict(
    provider="gemini", model="gemini-3.5-flash-lite", kind="chat", purpose="shopper", tokens_in=100, tokens_out=20,
    tokens_cached=5, tokens_thought=7, latency_ms=250, finish_reason="STOP", ok=True, error_kind=None,
    prompt_sha="a" * 12, session_id="s1", order_id="ORD-1", fallback=False, cost_usd=0.0001,
)  # fmt: skip


@pytest.fixture(autouse=True)
def _reset_recorder():
    yield
    observability.set_recorder(None)
    observability._initialized = False


def test_maps_usage_and_ids_without_content():
    a = row_to_attributes(ROW)
    assert a["gen_ai.operation.name"] == "chat"
    assert a["gen_ai.system"] == a["gen_ai.provider.name"] == "gemini"
    assert a["gen_ai.request.model"] == "gemini-3.5-flash-lite"
    assert a["gen_ai.usage.input_tokens"] == 100 and a["gen_ai.usage.output_tokens"] == 20
    assert a["gen_ai.response.finish_reasons"] == ["STOP"] and a["daraji.order_id"] == "ORD-1"
    assert not any("message" in k or "prompt_text" in k or "instruction" in k for k in a)
    assert "error.type" not in a


def test_none_values_are_dropped_and_errors_carry_error_type():
    assert "gen_ai.usage.input_tokens" not in row_to_attributes(ROW | {"tokens_in": None})
    assert row_to_attributes(ROW | {"ok": False, "error_kind": "unavailable"})["error.type"] == "unavailable"


def test_traces_url_appends_the_signal_path_once():
    assert traces_url("http://localhost:4318") == "http://localhost:4318/v1/traces"
    assert traces_url("http://c:4318/v1/traces/") == "http://c:4318/v1/traces"


def test_disabled_by_default_imports_nothing_from_opentelemetry():
    code = (
        "import sys\n"
        "from daraji_backend.config import Settings\n"
        "from daraji_backend import observability as o\n"
        "s = Settings(_env_file=None, OTEL_EXPORTER_OTLP_ENDPOINT='')\n"
        "assert o.init_tracing(s) is None\n"
        "o.record_llm_span({'model': 'm', 'latency_ms': 1})\n"
        "assert not [m for m in sys.modules if m.startswith('opentelemetry')], 'otel imported'\n"
        "print('ok')\n"
    )
    env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("OTEL_")}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr[-2000:]


def test_span_per_meter_call_with_in_memory_exporter():
    pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from opentelemetry.trace import StatusCode

    exp = InMemorySpanExporter()
    observability.set_recorder(observability.make_recorder(SimpleSpanProcessor(exp), service_name="t"))
    with usage.meter("gemini", "gemini-3.5-flash-lite", "chat") as m:
        m.record(tokens_in=100, tokens_out=20, finish_reason="STOP")
    with pytest.raises(RuntimeError):
        with usage.meter("groq", "openai/gpt-oss-20b", "json"):
            raise RuntimeError("boom")
    ok_span, err_span = exp.get_finished_spans()
    assert ok_span.name == "chat gemini-3.5-flash-lite"
    assert ok_span.attributes["gen_ai.usage.input_tokens"] == 100
    assert ok_span.attributes["gen_ai.system"] == "gemini"
    assert ok_span.end_time >= ok_span.start_time
    assert err_span.status.status_code == StatusCode.ERROR and err_span.attributes["error.type"] == "RuntimeError"
    assert err_span.attributes["daraji.purpose"] == "classifier"


def test_span_duration_matches_latency():
    pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exp = InMemorySpanExporter()
    observability.make_recorder(SimpleSpanProcessor(exp), service_name="t")(ROW)
    (span,) = exp.get_finished_spans()
    assert (span.end_time - span.start_time) // 1_000_000 == 250
    assert span.resource.attributes["service.name"] == "t"


def test_a_broken_recorder_never_breaks_the_llm_call():
    def boom(row):
        raise ValueError("exporter down")

    observability.set_recorder(boom)
    with usage.meter("gemini", "m", "chat") as m:
        m.record(tokens_in=1)
    # reaching here is the assertion


def test_init_tracing_with_endpoint_builds_an_otlp_recorder():
    pytest.importorskip("opentelemetry.exporter.otlp.proto.http.trace_exporter")
    from daraji_backend.config import Settings

    rec = observability.init_tracing(Settings(_env_file=None, OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:9"))
    assert callable(rec)
    observability._provider.shutdown()  # nothing listens on :9; shutdown must not hang or raise
