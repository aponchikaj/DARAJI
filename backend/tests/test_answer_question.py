"""AI-35 (tool part): answer_question calls retrieval.kb.answer_context lazily; KB text is ours (source=kb)."""

from __future__ import annotations

import builtins
import json
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import SYSTEM, TOOLS, Shopper, tools_for
from tests.test_shopper import ScriptedLLM, msg, tool

CHUNK = {"id": "tbc-hold-where-money", "title": "სად არის ფული", "text": "თანხა იბლოკება", "verified": True}


def kb_returns(monkeypatch, payload, calls=None):
    import daraji_backend.retrieval.kb as kb

    async def fake(query, lang=None, k=3):
        if calls is not None:
            calls.append((query, lang))
        return payload

    monkeypatch.setattr(kb, "answer_context", fake)


def test_tool_and_prompt_rules():
    assert "answer_question" in {t["name"] for t in TOOLS}
    assert "answer_question" not in {t["name"] for t in tools_for(kb=False)}
    assert "[kb:<id>]" in SYSTEM and "not in my sources" in SYSTEM
    assert "<ხშირი_კითხვები>" in SYSTEM and "სად არის ჩემი ფული?" in SYSTEM  # FAQ kept as the fallback


async def test_chunks_reach_the_model_with_ids_to_cite(h, monkeypatch):
    calls: list = []
    kb_returns(monkeypatch, {"ok": True, "source": "kb", "chunks": [CHUNK]}, calls)
    llm = ScriptedLLM(
        [
            msg(tool("answer_question", question="სად არის ჩემი ფული?")),
            msg(NS(type="text", text="თანხა იბლოკება [kb:tbc-hold-where-money]"), stop="end_turn"),
        ]
    )
    out = await Shopper(h.service, llm).chat("kb1", "სად არის ჩემი ფული?")
    res = json.loads(llm.seen_results[0][0]["content"])
    assert res["ok"] is True and res["source"] == "kb" and res["chunks"][0]["id"] == "tbc-hold-where-money"
    assert "<<" not in res["chunks"][0]["text"]  # our own text: not wrapped as untrusted merchant text
    assert calls == [("სად არის ჩემი ფული?", "ka")]
    event = next(e for e in out["events"] if e["type"] == "kb_sources")
    assert event["ids"] == ["tbc-hold-where-money"]
    assert event["chunks"][0]["id"] == "tbc-hold-where-money" and event["chunks"][0]["title"]
    assert any(e["action"] == "kb_lookup" for e in h.service.audit.entries())


async def test_nothing_found_says_not_in_my_sources(h, monkeypatch):
    kb_returns(monkeypatch, {"ok": True, "source": "kb", "chunks": [], "say": "not in my sources"})
    shopper = Shopper(h.service, ScriptedLLM([]))
    s = shopper.session("kb2")
    s.lang = "en"
    res = await shopper._run_tool(s, "answer_question", {"question": "weather in Paris?"})
    assert res == {"ok": True, "source": "kb", "chunks": [], "say": "not in my sources"}


async def test_missing_module_or_broken_kb_is_a_clean_error(h, monkeypatch):
    shopper = Shopper(h.service, ScriptedLLM([]))
    s = shopper.session("kb3")
    real_import = builtins.__import__

    def no_kb(name, *args, **kwargs):
        if name == "daraji_backend.retrieval.kb":
            raise ModuleNotFoundError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_kb)
    assert await shopper._run_tool(s, "answer_question", {"question": "x"}) == {
        "ok": False,
        "error": "KB unavailable",
    }
    monkeypatch.setattr(builtins, "__import__", real_import)

    import daraji_backend.retrieval.kb as kb

    async def broken(query, lang=None, k=3):
        raise RuntimeError("no index")

    monkeypatch.setattr(kb, "answer_context", broken)
    assert (await shopper._run_tool(s, "answer_question", {"question": "x"}))["error"] == "KB unavailable"
    assert any(e["action"] == "kb_unavailable" for e in h.service.audit.entries())
