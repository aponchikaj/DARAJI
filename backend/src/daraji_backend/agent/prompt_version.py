"""Prompt version: a short hash of a system prompt + tool schemas, written into audit entries.

Changing a prompt or a tool description changes the hash, so an audit entry tells which prompt
version made a tool call or a verdict.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def prompt_sha(system: str, tools: list[dict] | None = None, schema: dict | None = None) -> str:
    payload: dict[str, Any] = {"system": system, "tools": tools or [], "schema": schema or {}}
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def llm_meta(llm: Any, *, use_context: bool = True) -> dict[str, str | None]:
    """Which provider and model answered the last call.

    Prefers agent.llm.last_call() (a per-task ContextVar: no mix-ups between concurrent chat
    sessions); falls back to the instance attributes (FallbackLLM.last_provider, provider/model).
    """
    if use_context:
        from daraji_backend.agent.llm import last_call

        provider, model = last_call()
        if provider:
            return {"provider": provider, "model": model}
    provider = getattr(llm, "last_provider", None) or getattr(llm, "provider", None)
    model = getattr(llm, "last_model", None) or getattr(llm, "model", None)
    return {"provider": provider, "model": model}
