"""Session <-> plain JSON for the chat_sessions table (AI-20).

Messages are stored as provider-neutral blocks: user text (str), tool_result dicts, and assistant
text / tool_use blocks. Provider raw objects (GeminiContent.raw with thought signatures, SDK objects)
are never stored; other block kinds (e.g. Anthropic thinking) are dropped. Restored assistant blocks are
SimpleNamespace objects (attribute access like the live provider blocks), tagged with their provider class
so FallbackLLM stickiness still sees which provider answered.

Not stored: events (current turn only), busy, buy_best, user_text, plan_commits (per-turn inputs).
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any

from daraji_backend.agent.llm import GeminiContent, GroqContent

VERSION = 1
_PROVIDER_CONTENT = {"gemini": GeminiContent, "groq": GroqContent}
_PLAIN_FIELDS = (
    "mandate_id",
    "checkouts",
    "steps",
    "turn",
    "lang",
    "marker",
    "history_events",
    "last_decision",
    "seen",  # AI-43: {"merchant_id:product_id": promo_id} from search/research
    "plan",  # AI-43: committed candidates
)


def _get(b: Any, key: str) -> Any:
    return b.get(key) if isinstance(b, dict) else getattr(b, key, None)


def _assistant_block(b: Any) -> dict | None:
    kind = _get(b, "type")
    if kind == "text":
        return {"type": "text", "text": _get(b, "text") or ""}
    if kind == "tool_use":
        return {"type": "tool_use", "id": _get(b, "id"), "name": _get(b, "name"), "input": dict(_get(b, "input") or {})}
    return None  # thinking / provider-specific blocks: not replayable without their signatures


def _user_block(b: Any) -> dict:
    if isinstance(b, dict):
        return dict(b)
    kind = _get(b, "type")
    if kind == "tool_result":
        return {
            "type": "tool_result",
            "tool_use_id": _get(b, "tool_use_id"),
            "content": _get(b, "content"),
            "is_error": bool(_get(b, "is_error")),
        }
    return {"type": "text", "text": _get(b, "text") or ""}


def dump_message(m: dict) -> dict:
    content = m["content"]
    if isinstance(content, str):
        return {"role": m["role"], "content": content}
    if m["role"] == "assistant":
        out: dict[str, Any] = {
            "role": "assistant",
            "content": [x for x in (_assistant_block(b) for b in content) if x is not None],
        }
        provider = getattr(content, "provider", None)
        if provider in _PROVIDER_CONTENT:
            out["provider"] = provider
        return out
    return {"role": m["role"], "content": [_user_block(b) for b in content]}


def load_message(m: dict) -> dict:
    content = m.get("content")
    if isinstance(content, str) or m.get("role") != "assistant":
        return {"role": m.get("role", "user"), "content": content if content is not None else ""}
    blocks = _PROVIDER_CONTENT.get(m.get("provider"), list)()  # raw stays None: rebuilt from blocks
    blocks.extend(SimpleNamespace(**b) for b in content or [])
    return {"role": "assistant", "content": blocks}


def _research_out(r: dict) -> dict:
    out = {k: list(v) if isinstance(v, tuple) else v for k, v in r.items() if k != "prior"}
    if r.get("prior"):
        out["prior"] = [_research_out(p) for p in r["prior"]]
    return out


def _research_in(r: dict) -> dict:
    """chosen / best are (merchant_id, product_id) tuples; JSON made them lists. The AI-87 guard compares
    them with tuples, so a list left here would silently disable it after a restore (also in "prior")."""
    out = {k: tuple(v) if k in ("chosen", "best") and isinstance(v, list) else v for k, v in r.items() if k != "prior"}
    if isinstance(r.get("prior"), list):
        out["prior"] = [_research_in(p) for p in r["prior"] if isinstance(p, dict)]
    return out


def dump(s: Any) -> dict:
    """Session -> JSON-serializable dict (json.dumps-safe)."""
    research = _research_out(s.research) if s.research else s.research
    return {
        "v": VERSION,
        "session_id": s.session_id,
        "messages": [dump_message(m) for m in s.messages],
        **{k: getattr(s, k) for k in _PLAIN_FIELDS},
        "research": research,
        "turn_log": list(s.turn_log),
        "last_active": s.last_active.isoformat(),
    }


def load(data: dict, session_cls: type) -> Any:
    """dict from dump() -> a new Session. Unknown or missing keys keep the dataclass defaults."""
    s = session_cls(str(data.get("session_id") or ""))
    s.messages = [load_message(m) for m in data.get("messages") or []]
    for k in _PLAIN_FIELDS:
        if data.get(k) is not None:
            setattr(s, k, data[k])
    research = data.get("research")
    if research:
        s.research = _research_in(research)
    s.turn_log = list(data.get("turn_log") or [])
    if data.get("last_active"):
        try:
            s.last_active = datetime.fromisoformat(data["last_active"])
        except (TypeError, ValueError):
            pass
    return s
