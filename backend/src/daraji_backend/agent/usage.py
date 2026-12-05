"""LLM usage metering (AI-49, AI-54): one row per provider call, written to a pluggable sink.

llm.py reports every chat / json_from_images call through `meter(...)`; this module adds the caller's context
(session, order, purpose, prompt hash), the fallback flag and an estimated cost, then hands the row to the sink.
The sink is set by the orchestrator (DB.insert_llm_call); the default is a no-op, so llm.py stays DB-free.

Rows never contain prompt text, images, tool arguments or keys: only counts, ids, timings and hashes.

Callers tag their calls:
    with llm_context(session_id="demo", purpose="shopper"):
        await llm.chat(...)
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

log = logging.getLogger("daraji.llm_usage")

# =============================================================================== prices (estimates)

# USD per 1M tokens: (input, output, cached input, cache write). Output includes thinking/reasoning tokens.
# Estimates read from the providers' public price pages on 2026-12-05 (paid tier, standard, no batch);
# re-check before quoting numbers. A model missing here gets cost_usd = NULL.
PRICES: dict[str, tuple[float, float, float, float]] = {
    # https://aistudio.google.com/docs/pricing (Gemini API paid tier; output price includes thinking tokens)
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.03, 0.30),
    "gemini-3.1-flash-lite": (0.25, 1.50, 0.025, 0.25),
    "gemini-2.5-flash-lite": (0.10, 0.40, 0.01, 0.10),
    # https://platform.claude.com/docs/en/about-claude/pricing (cache hit 0.1x, 5-minute cache write 1.25x)
    "claude-opus-5": (5.00, 25.00, 0.50, 6.25),
    # https://console.groq.com/docs/models (no cached-input price listed: cached tokens billed as input)
    "openai/gpt-oss-120b": (0.33, 0.71, 0.33, 0.33),
    "openai/gpt-oss-20b": (0.17, 0.36, 0.17, 0.17),
    "qwen/qwen3.8-27b": (0.80, 4.00, 0.80, 0.80),
}


def cost_usd(
    model: str,
    tokens_in: int | None,
    tokens_out: int | None,
    tokens_cached: int | None = None,
    tokens_cache_write: int | None = None,
) -> float | None:
    """Estimated cost of one call. tokens_in is the whole prompt (cached and cache-write tokens included)."""
    price = PRICES.get(model.removeprefix("models/"))
    if price is None or (tokens_in is None and tokens_out is None):
        return None
    p_in, p_out, p_cached, p_write = price
    cached, write = tokens_cached or 0, tokens_cache_write or 0
    fresh = max((tokens_in or 0) - cached - write, 0)
    total = fresh * p_in + cached * p_cached + write * p_write + (tokens_out or 0) * p_out
    return round(total / 1_000_000, 8)


# =============================================================================== caller context

_CTX: contextvars.ContextVar[dict[str, str | None] | None] = contextvars.ContextVar("daraji_llm_ctx", default=None)
_BACKUP: contextvars.ContextVar[bool] = contextvars.ContextVar("daraji_llm_backup", default=False)


@contextmanager
def llm_context(
    session_id: str | None = None,
    order_id: str | None = None,
    purpose: str | None = None,
    prompt_sha: str | None = None,
) -> Iterator[None]:
    """Tag every LLM call made inside the block. None keeps the value of an outer llm_context."""
    new = dict(_CTX.get() or {})
    for key, value in (("session_id", session_id), ("order_id", order_id), ("purpose", purpose)):
        if value is not None:
            new[key] = value
    if prompt_sha is not None:
        new["prompt_sha"] = prompt_sha
    token = _CTX.set(new)
    try:
        yield
    finally:
        _CTX.reset(token)


@contextmanager
def as_backup() -> Iterator[None]:
    """FallbackLLM: calls inside the block are answered by the backup provider (row.fallback = true)."""
    token = _BACKUP.set(True)
    try:
        yield
    finally:
        _BACKUP.reset(token)


# =============================================================================== sink

Sink = Callable[[dict[str, Any]], None]
_sink: Sink | None = None
_offload = False  # True: a blocking sink (DB insert) runs in a worker thread when an event loop is running
_pending: set[asyncio.Future] = set()  # offloaded writes not finished yet (flush() awaits them)
_session_costs: dict[str, float] = {}  # this process: session_id -> summed cost_usd (budget check, no DB trip)


def set_usage_sink(sink: Sink | None, *, offload: bool = False) -> None:
    """Where rows go (e.g. DB.insert_llm_call). None = drop rows (default).

    offload=True for a blocking sink: inside a running event loop each row is written by the default executor
    (loop.run_in_executor), so a slow database never stalls other requests; without a loop it runs inline.
    The sink itself must be thread-safe (DB.insert_llm_call takes the DB lock).
    """
    global _sink, _offload
    _sink, _offload = sink, offload


def _store(sink: Sink, row: dict[str, Any]) -> None:
    try:
        sink(row)
    except Exception as exc:  # noqa: BLE001
        log.warning("llm_calls row not stored: %s", type(exc).__name__)


def emit(row: dict[str, Any]) -> None:
    """Hand one row to the sink. Never raises: metering must not break an LLM call."""
    sid, cost = row.get("session_id"), row.get("cost_usd")
    if sid and cost:
        _session_costs[sid] = _session_costs.get(sid, 0.0) + cost  # in-process: the budget check stays exact
    sink = _sink
    if sink is None:
        return
    if _offload:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is not None:
            try:
                fut = loop.run_in_executor(None, _store, sink, row)
            except RuntimeError:  # executor shut down (loop closing): write inline
                _store(sink, row)
                return
            _pending.add(fut)
            fut.add_done_callback(_pending.discard)
            return
    _store(sink, row)


async def flush() -> None:
    """Wait for offloaded rows of the current loop (tests, shutdown). Rows from other loops are skipped."""
    loop = asyncio.get_running_loop()
    mine = [f for f in list(_pending) if f.get_loop() is loop]
    if mine:
        await asyncio.gather(*mine, return_exceptions=True)


def session_cost(session_id: str) -> float:
    """Estimated USD spent by LLM calls tagged with this session in this process (unknown prices count 0)."""
    return _session_costs.get(session_id, 0.0)


def budget_exceeded(session_id: str, budget: float) -> bool:
    """AI-54: True when the session's spend reached `budget` (SESSION_BUDGET_USD). budget <= 0 = no limit."""
    return budget > 0 and session_cost(session_id) >= budget


def seed_session(session_id: str, cost: float) -> None:
    """A session restored from the database (idle TTL, restart) keeps what it already spent: the budget
    counter starts at the stored llm_calls sum, never below what this process counted."""
    if cost and cost > 0:
        _session_costs[session_id] = max(_session_costs.get(session_id, 0.0), float(cost))


def forget_session(session_id: str) -> None:
    """AI-67: drop an expired session's in-memory cost counter (llm_calls rows in the database stay)."""
    _session_costs.pop(session_id, None)


def reset_session_costs() -> None:
    _session_costs.clear()


# =============================================================================== meter


def _default_purpose(kind: str, images: int) -> str:
    # chat is only the Shopper's tool loop; json with photos is the Inspector, text-only json the classifier
    if kind == "chat":
        return "shopper"
    return "inspector" if images else "classifier"


class Meter:
    """Collects one call's usage; `meter()` emits it when the block ends (success or error)."""

    def __init__(self, provider: str, model: str, kind: str, images: int = 0):
        self.provider, self.model, self.kind, self.images = provider, model, kind, images
        self.tokens_in: int | None = None
        self.tokens_out: int | None = None
        self.tokens_cached: int | None = None
        self.tokens_thought: int | None = None
        self.tokens_cache_write: int | None = None
        self.finish_reason: str | None = None

    def record(self, **fields: Any) -> None:
        """tokens_in / tokens_out / tokens_cached / tokens_thought / tokens_cache_write / finish_reason / model."""
        for key, value in fields.items():
            if value is not None and hasattr(self, key):
                setattr(self, key, value)

    def row(self, latency_ms: int, error_kind: str | None) -> dict[str, Any]:
        ctx = _CTX.get() or {}
        return {
            "provider": self.provider,
            "model": self.model,
            "kind": self.kind,
            "purpose": ctx.get("purpose") or _default_purpose(self.kind, self.images),
            "session_id": ctx.get("session_id"),
            "order_id": ctx.get("order_id"),
            "prompt_sha": ctx.get("prompt_sha"),
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "tokens_cached": self.tokens_cached,
            "tokens_thought": self.tokens_thought,
            "latency_ms": latency_ms,
            "finish_reason": self.finish_reason,
            "ok": error_kind is None,
            "error_kind": error_kind,
            "fallback": _BACKUP.get(),
            "cost_usd": cost_usd(
                self.model, self.tokens_in, self.tokens_out, self.tokens_cached, self.tokens_cache_write
            ),
        }


@contextmanager
def meter(provider: str, model: str, kind: str, images: int = 0) -> Iterator[Meter]:
    """Time one provider call and emit its row. Errors propagate; their LLMError.kind becomes error_kind."""
    m = Meter(provider, model, kind, images)
    start = time.perf_counter()
    error_kind: str | None = None
    try:
        yield m
    except BaseException as exc:
        kind_attr = getattr(exc, "kind", None)
        if isinstance(kind_attr, str):
            error_kind = kind_attr  # LLMError taxonomy: unavailable / refused / truncated / invalid / auth
        else:
            error_kind = type(exc).__name__ if isinstance(exc, Exception) else "cancelled"
        raise
    finally:
        row = m.row(int((time.perf_counter() - start) * 1000), error_kind)
        emit(row)
        try:  # AI-55: one OTel GenAI span per call; no-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set
            from daraji_backend import observability

            observability.record_llm_span(row)
        except Exception:  # noqa: BLE001 - tracing must never break an LLM call
            pass


def emit_failure(provider: str, model: str, kind: str, error_kind: str, *, images: int = 0, finish_reason: str) -> None:
    """A call that failed before reaching the provider (LLM_FAULT_INJECT): logged so the fallback shows in data."""
    m = Meter(provider, model, kind, images)
    m.finish_reason = finish_reason
    emit(m.row(0, error_kind))
