"""What the Shopper sends each turn besides the history: a short <state> block and a masked history.

The state block carries the facts the model must not re-derive from a long history: the Tbilisi
date and weekday (for "პარასკევამდე"), the reply language, the mandate, open checkouts, blocked
merchants and the last Policy decision. It is attached to the current user message only, so the
system prompt stays byte-stable (prompt caching) and old turns stay small.

Observation masking: tool results older than the last KEEP_RECENT_RESULT_TURNS rounds are replaced
by a one-line JSON that keeps only ids and outcomes. tool_use / tool_result pairing is untouched.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from daraji_backend.util.clock import now_tbilisi, weekday_en, weekday_ka

KEEP_RECENT_RESULT_TURNS = 2
KEEP_KEYS = (
    "ok",
    "error",
    "mandate_id",
    "merchant_id",
    "product_id",
    "reservation_id",
    "checkout_id",
    "order_id",
    "outcome",
    "state",
    "failed_rules",
    "total",
)


def state_block(
    *,
    lang: str,
    marker: str,
    mandate: Any | None,
    checkouts: dict[str, dict],
    blocked_merchants: list[str],
    last_decision: dict | None,
    now: datetime | None = None,
) -> str:
    t = now_tbilisi(now)
    lines = [
        "<state>",
        f"date: {t.date().isoformat()} ({weekday_ka(t.date())} / {weekday_en(t.date())}), "
        f"Tbilisi time {t.strftime('%H:%M')}",
        f"reply_language: {lang}",
        f"merchant_text_marker: {marker}",
    ]
    if mandate is None:
        lines.append("mandate: none yet (call propose_mandate first)")
    else:
        terms = mandate.terms
        lines.append(
            f"mandate: {mandate.mandate_id} status={mandate.status} max={terms.max_amount:g} {terms.currency} "
            f"categories={','.join(terms.categories)} deadline={terms.deadline.isoformat()} "
            f"cashback_required={'yes' if terms.require_cashback else 'no'} "
            f"auto_approve_limit={terms.auto_approve_limit:g}"
        )
        if mandate.status == "draft":
            lines.append("mandate_note: waiting for the user's signature on screen; request_purchase will fail")
    if checkouts:
        items = [f"{cid} ({c['merchant_id']}, {c.get('total', '?')} GEL)" for cid, c in checkouts.items()]
        lines.append("open_checkouts: " + "; ".join(items))
    if blocked_merchants:
        lines.append("blocked_merchants: " + ", ".join(sorted(blocked_merchants)))
    if last_decision:
        lines.append(
            f"last_decision: {last_decision.get('order_id')} {last_decision.get('outcome')} "
            f"state={last_decision.get('state')} failed={','.join(last_decision.get('failed_rules') or []) or '-'}"
        )
    lines.append("</state>")
    return "\n".join(lines)


def _mask_result(content: Any) -> str:
    try:
        data = json.loads(content) if isinstance(content, str) else content
    except (json.JSONDecodeError, TypeError):
        return json.dumps({"masked": True}, ensure_ascii=False)
    if not isinstance(data, dict):
        return json.dumps({"masked": True}, ensure_ascii=False)
    kept = {k: data[k] for k in KEEP_KEYS if k in data}
    kept["masked"] = True
    return json.dumps(kept, ensure_ascii=False, default=str)


def view_for_llm(messages: list[dict], state: str, keep_recent: int = KEEP_RECENT_RESULT_TURNS) -> list[dict]:
    """A copy of the history for one LLM call: masked old tool results + state on the current user turn.

    The stored history is never modified.
    """
    result_turns = [i for i, m in enumerate(messages) if m["role"] == "user" and isinstance(m["content"], list)]
    old = set(result_turns[:-keep_recent]) if keep_recent else set(result_turns)
    current_user = max(
        (i for i, m in enumerate(messages) if m["role"] == "user" and isinstance(m["content"], str)), default=None
    )
    out: list[dict] = []
    for i, m in enumerate(messages):
        if i in old:
            blocks = [
                {**b, "content": _mask_result(b.get("content"))} if b.get("type") == "tool_result" else b
                for b in m["content"]
            ]
            out.append({"role": "user", "content": blocks})
        elif i == current_user:
            out.append({"role": "user", "content": f"{state}\n\n{m['content']}"})
        else:
            out.append(m)
    return out


# Budgets for one request. Gemini has a large window: the default only stops runaway histories.
# Groq free tier allows about 8K tokens per minute on gpt-oss (05-groq-fallback.md section 4), so a
# request answered by the backup must stay well under it. Georgian tokenizes at roughly 1-2
# characters per token, so the estimate is deliberately pessimistic.
MAX_INPUT_TOKENS_EST = 24000
BACKUP_INPUT_TOKENS_EST = 6000
CHARS_PER_TOKEN_EST = 2.0


def estimate_tokens(*parts: Any) -> int:
    blob = "".join(p if isinstance(p, str) else json.dumps(p, ensure_ascii=False, default=str) for p in parts)
    return int(len(blob) / CHARS_PER_TOKEN_EST)


def fit_budget(
    messages: list[dict], state: str, system: str, tools: list[dict], budget: int = MAX_INPUT_TOKENS_EST
) -> list[dict]:
    """The least-masked view that fits the budget: keep 2 recent tool-result rounds, then 1.

    The newest round is never masked: the model must see the results it is reacting to. If even
    that does not fit, the most-masked view is returned (the provider decides).
    """
    fixed = estimate_tokens(system, tools)
    view: list[dict] = []
    for keep in (KEEP_RECENT_RESULT_TURNS, 1):
        view = view_for_llm(messages, state, keep_recent=keep)
        if fixed + estimate_tokens(_plain(view)) <= budget:
            return view
    return view


def _plain(view: list[dict]) -> list[Any]:
    out: list[Any] = []
    for m in view:
        content = m["content"]
        if isinstance(content, str):
            out.append(content)
        else:
            out.extend(
                b.get("content") if isinstance(b, dict) else getattr(b, "text", None) or getattr(b, "input", "")
                for b in content
            )
    return out
