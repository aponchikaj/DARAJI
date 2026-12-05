"""AI-20: chat sessions survive a backend restart (daraji.chat_sessions, agent/session_store.py)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent import session_store
from daraji_backend.agent.llm import GeminiContent, GroqContent, LLMInvalid, LLMUnavailable
from daraji_backend.agent.shopper import Session, Shopper
from daraji_backend.orchestrator.db import DB
from tests.test_shopper import ScriptedLLM, msg, tool


def test_db_roundtrip_upsert_and_delete(pg_schema):
    db = DB(*pg_schema)
    assert db.load_session("s1") is None
    db.save_session("s1", {"messages": ["a"], "turn": 1})
    db.save_session("s1", {"messages": ["a", "b"], "turn": 2})
    assert db.load_session("s1") == {"messages": ["a", "b"], "turn": 2}
    assert db.delete_session("s1") is True
    assert db.load_session("s1") is None and db.delete_session("s1") is False
    db.close()


def _session() -> Session:
    blocks = GeminiContent()
    blocks.raw = object()  # provider raw is never stored
    blocks += [
        NS(type="text", text="ვეძებ"),
        NS(type="tool_use", id="c1", name="search_products", input={"query": "q"}),
    ]
    s = Session("s1")
    s.messages = [
        {"role": "user", "content": "მინდა ყურსასმენი"},
        {"role": "assistant", "content": blocks},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": '{"ok": true}'}]},
        {"role": "assistant", "content": GroqContent([NS(type="thinking", thinking="x"), NS(type="text", text="ok")])},
        {"role": "assistant", "content": [{"type": "text", "text": "summary ack"}]},
    ]
    s.mandate_id, s.turn, s.lang = "MND-1001", 1, "en"
    s.checkouts = {"CO-1": {"merchant_id": "merchant_a", "jwt": "j", "total": 129.0}}
    s.research = {"chosen": ("merchant_b", "p1"), "best": ("merchant_a", "p2"), "verdict": "switch_recommended"}
    return s


def test_dump_is_plain_json_and_load_restores_block_shapes():
    s = _session()
    data = json.loads(json.dumps(session_store.dump(s)))  # must be plain JSON
    assert "raw" not in json.dumps(data)
    s2 = session_store.load(data, Session)
    assert (s2.mandate_id, s2.lang, s2.turn, s2.marker) == ("MND-1001", "en", 1, s.marker)
    assert s2.checkouts["CO-1"]["jwt"] == "j"
    assert s2.research["chosen"] == ("merchant_b", "p1") and s2.research["best"] == ("merchant_a", "p2")
    use = s2.messages[1]["content"]
    assert isinstance(use, GeminiContent) and use.raw is None
    assert (use[1].type, use[1].id, use[1].name, use[1].input) == ("tool_use", "c1", "search_products", {"query": "q"})
    assert s2.messages[2]["content"][0]["tool_use_id"] == "c1"  # tool results stay dicts
    groq = s2.messages[3]["content"]
    assert isinstance(groq, GroqContent) and [b.type for b in groq] == ["text"]  # thinking dropped
    assert s2.messages[4]["content"][0].text == "summary ack"
    assert len(s2.messages) == len(s.messages)  # every message restored


async def test_restart_restores_history_mandate_checkouts_and_lang(h):
    deadline = (date.today() + timedelta(days=5)).isoformat()
    gem = GeminiContent([NS(type="text", text="Mandate ready")])
    gem.raw = object()
    llm = ScriptedLLM(
        [
            msg(
                tool(
                    "propose_mandate",
                    max_amount=300,
                    categories=["headphones"],
                    deadline=deadline,
                    require_cashback=False,
                    description_ka="ყურსასმენი",
                )
            ),
            NS(content=gem, stop_reason="end_turn"),
            msg(NS(type="text", text="Fine"), stop="end_turn"),
        ]
    )
    first = Shopper(h.service, llm)
    out = await first.chat("s1", "headphones up to 300 GEL")
    first.sessions["s1"].checkouts["CO-9"] = {"merchant_id": "merchant_a", "jwt": "jwt-9", "total": 99.0}
    await first.chat("s1", "thanks")

    stored = h.service.db.load_session("s1")
    assert "raw" not in json.dumps(stored)

    restarted = Shopper(h.service, ScriptedLLM([]))  # new process: empty in-memory sessions
    s = restarted.session("s1")
    assert s.restored and s.mandate_id == out["mandate_id"] and s.lang == "en" and s.turn == 2
    assert s.checkouts["CO-9"]["jwt"] == "jwt-9"
    assert [m["role"] for m in s.messages] == ["user", "assistant", "user", "assistant", "user", "assistant"]
    assert s.messages[1]["content"][0].type == "tool_use"
    assert getattr(s.messages[3]["content"], "raw", None) is None
    assert [e["user"] for e in s.turn_log] == ["headphones up to 300 GEL", "thanks"]
    assert restarted.session("other").messages == []  # unknown ids are still fresh sessions


class RejectsRestoredHistory:
    """Gemini 3 stand-in: rejects any history longer than the current turn, as with missing thought signatures."""

    provider, model = "gemini", "m"

    def __init__(self):
        self.calls: list[int] = []

    async def chat(self, *, system, messages, tools):
        self.calls.append(len(messages))
        if len(messages) > 1:
            raise LLMInvalid("LLM API 400: missing thought_signature")
        return NS(content=[NS(type="text", text="პასუხი")], stop_reason="end_turn")


def _seed(h, sid: str) -> None:
    s = Session(sid)
    s.messages = [
        {"role": "user", "content": "ძველი"},
        {"role": "assistant", "content": [NS(type="text", text="ძველი პასუხი")]},
    ]
    s.mandate_id = "MND-1"
    h.service.db.save_session(sid, session_store.dump(s))


async def test_restored_history_rejected_once_retries_with_current_turn_only(h):
    _seed(h, "r1")
    llm = RejectsRestoredHistory()
    shopper = Shopper(h.service, llm)
    out = await shopper.chat("r1", "ახალი")
    assert not out.get("error") and out["reply"] == "პასუხი"
    assert llm.calls == [3, 1]
    s = shopper.sessions["r1"]
    assert s.messages[0]["content"] == "ახალი" and len(s.messages) == 2 and not s.restored
    assert s.mandate_id == "MND-1"  # state survives the dropped history
    assert any(e["action"] == "restored_history_dropped" for e in h.service.audit.entries())


async def test_retry_failure_keeps_the_old_history(h):
    _seed(h, "r2")

    class Down:
        provider, model = "gemini", "m"

        async def chat(self, *, system, messages, tools):
            raise LLMInvalid("bad request")

    out = await Shopper(h.service, Down()).chat("r2", "ახალი")
    assert out["error"] is True
    assert [m["content"] for m in h.service.db.load_session("r2")["messages"]][0] == "ძველი"


async def test_no_retry_for_outages_or_live_sessions(h):
    _seed(h, "r3")

    class Outage:
        provider, model = "gemini", "m"
        calls = 0

        async def chat(self, *, system, messages, tools):
            Outage.calls += 1
            raise LLMUnavailable("down")

    out = await Shopper(h.service, Outage()).chat("r3", "ახალი")
    assert out["error"] is True and Outage.calls == 1
