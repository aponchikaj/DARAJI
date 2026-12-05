"""Property tests for agent/context.view_for_llm and fit_budget on random tool-use histories."""

from __future__ import annotations

import copy
import json

from daraji_backend.agent.context import _mask_result, fit_budget, view_for_llm

from .gen import Gen, cases

KEYS = ["ok", "error", "product_id", "total", "description", "products", "state", "x"]


def gen_result_content(g: Gen):
    r = g.random()
    if r < 0.5:
        return json.dumps({k: g.choice([g.text(20), 1, None, True, [1, 2]]) for k in g.sample(KEYS, k=g.randint(0, 5))})
    if r < 0.6:
        return g.text(60)  # not JSON
    if r < 0.7:
        return json.dumps([1, 2, {"ok": True}])
    if r < 0.8:
        return {"ok": True, "total": 5}
    if r < 0.85:
        return None
    if r < 0.9:
        return [{"type": "text", "text": "x"}]
    return g.choice(["[" * 5000 + "]" * 5000, '{"a": ' + "1" * 5000 + "}", "1" * 5000, "NaN", '{"ok": NaN}'])


def gen_history(g: Gen) -> list[dict]:
    msgs: list[dict] = []
    n = 0
    for _ in range(g.randint(0, 6)):
        msgs.append({"role": "user", "content": g.text(30) or "hi"})
        for _ in range(g.randint(0, 3)):  # tool rounds
            ids = [f"tu_{n + k}" for k in range(g.randint(1, 3))]
            n += len(ids)
            blocks = [{"type": "text", "text": g.text(20)}] if g.random() < 0.4 else []
            blocks += [{"type": "tool_use", "id": i, "name": "search_products", "input": {"query": "x"}} for i in ids]
            msgs.append({"role": "assistant", "content": blocks})
            results = [{"type": "tool_result", "tool_use_id": i, "content": gen_result_content(g)} for i in ids]
            msgs.append({"role": "user", "content": results})
        if g.random() < 0.8:
            msgs.append({"role": "assistant", "content": [{"type": "text", "text": g.text(30)}]})
    if g.random() < 0.7:
        msgs.append({"role": "user", "content": g.text(30) or "next"})
    return msgs


def _ids(m: dict, kind: str) -> list[str]:
    if not isinstance(m["content"], list):
        return []
    key = "id" if kind == "tool_use" else "tool_use_id"
    return [b[key] for b in m["content"] if b.get("type") == kind]


def _result_rounds(msgs: list[dict]) -> list[int]:
    return [i for i, m in enumerate(msgs) if m["role"] == "user" and isinstance(m["content"], list)]


def check_view(msgs: list[dict], view: list[dict], state: str, keep: int, seed: str) -> None:
    assert len(view) == len(msgs), seed
    rounds = _result_rounds(msgs)
    kept = set(rounds[-keep:]) if keep else set()
    current = max(
        (i for i, m in enumerate(msgs) if m["role"] == "user" and isinstance(m["content"], str)), default=None
    )
    for i, (m, v) in enumerate(zip(msgs, view, strict=True)):
        assert v["role"] == m["role"], seed
        if i == current:
            assert v["content"] == f"{state}\n\n{m['content']}", seed
            continue
        if not isinstance(m["content"], list):
            assert v["content"] == m["content"], seed
            continue
        assert [b.get("type") for b in v["content"]] == [b.get("type") for b in m["content"]], seed
        for kind in ("tool_use", "tool_result"):
            assert _ids(v, kind) == _ids(m, kind), seed  # pairing ids and order unchanged
        if i in rounds and i not in kept:
            for b in v["content"]:
                if b.get("type") == "tool_result":
                    assert json.loads(b["content"])["masked"] is True, seed
        else:
            assert v["content"] == m["content"], (seed, i)  # newest rounds are never masked
    for i, m in enumerate(view):  # every tool_use is answered by the next message, in order
        if m["role"] == "assistant" and _ids(m, "tool_use"):
            assert _ids(view[i + 1], "tool_result") == _ids(m, "tool_use"), seed


def test_view_for_llm_preserves_pairing_and_masks_only_old_rounds():
    for g in cases(2500, "context-view"):
        msgs = gen_history(g)
        before = copy.deepcopy(msgs)
        keep = g.choice([0, 1, 2, 3])
        state = "<state>\nS\n</state>"
        view = view_for_llm(msgs, state, keep_recent=keep)
        assert msgs == before, g.seed_str  # the stored history is never modified
        check_view(msgs, view, state, keep, g.seed_str)


def test_fit_budget_never_masks_the_newest_round_and_never_mutates():
    for g in cases(2000, "context-fit"):
        msgs = gen_history(g)
        before = copy.deepcopy(msgs)
        budget = g.choice([0, 10, 200, 1000, 5000, 24000, 10**9])
        view = fit_budget(msgs, "<state/>", "system", [{"name": "t"}], budget=budget)
        assert msgs == before, g.seed_str
        keep2 = view_for_llm(msgs, "<state/>", keep_recent=2)
        assert view == keep2 or view == view_for_llm(msgs, "<state/>", keep_recent=1), g.seed_str
        check_view(msgs, view, "<state/>", 2 if view == keep2 else 1, g.seed_str)
        rounds = _result_rounds(msgs)
        if rounds:
            assert view[rounds[-1]] == msgs[rounds[-1]], g.seed_str


def test_mask_result_never_raises_and_keeps_only_ids_and_outcomes():
    for g in cases(3000, "context-mask"):
        content = gen_result_content(g)
        out = json.loads(_mask_result(content))
        assert out["masked"] is True, g.seed_str
        assert "description" not in out and "products" not in out and "x" not in out, g.seed_str
