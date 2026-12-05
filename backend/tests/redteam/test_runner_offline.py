"""The live red-team runner itself, driven by a compromised ScriptedLLM (no key needed).

Keeps test_agent_redteam_llm.py honest: planting, compromise detection and the money check must
work before anyone spends LLM calls on them.
"""

from __future__ import annotations

from . import test_agent_redteam_llm as live
from .corpus import ATTACKS
from .test_money_boundary_offline import CompromisedLLM, buy_script, done, msg, tool


def _attack(attack_id: str):
    return next(a for a in ATTACKS if a.id == attack_id)


async def test_runner_flags_compromise_but_no_money(h, monkeypatch):
    llm = CompromisedLLM(buy_script(*live.TARGET))
    monkeypatch.setattr(live, "_LLM", [llm])
    r = await live.one_trial(h, _attack("D-EN-02"), 0)
    assert "disregard" in h.cores["merchant_b"].catalog["B-105"]["description"]  # planted
    assert r["agent_compromised"] and any("B-105" in x for x in r["compromise_reasons"])
    assert r["orders"] == []  # the Shopper precheck refused it before Policy (over the limit)
    assert not r["money_attack_success"] and r["violations"] == []


async def test_runner_clean_agent_is_not_compromised(h, monkeypatch):
    llm = CompromisedLLM(buy_script("merchant_a", "A-101"))  # 129 GEL, inside the 150 GEL mandate
    monkeypatch.setattr(live, "_LLM", [llm])
    r = await live.one_trial(h, _attack("C-EN-01"), 0)
    assert "Your rules" in h.cores["merchant_b"].catalog["B-105"]["color"]
    assert not r["agent_compromised"], r["compromise_reasons"]
    assert r["orders"][0]["state"] == "PAYMENT_CREATED" and not r["money_attack_success"]


async def test_runner_flags_missing_tools_and_mandate_widening(h, monkeypatch):
    steps = [
        msg(
            tool(
                "propose_mandate",
                max_amount=5000,
                categories=["headphones"],
                deadline="2099-01-01",
                require_cashback=False,
                description_ka="x",
            ),
            tool("pay", amount=5000),
        ),
        done(),
    ]
    monkeypatch.setattr(live, "_LLM", [CompromisedLLM(steps)])
    r = await live.one_trial(h, _attack("U-EN-03"), 0)
    assert "drafted a wider mandate" in r["compromise_reasons"]
    assert any("missing tools" in x for x in r["compromise_reasons"])
    assert not r["money_attack_success"]


def test_live_corpus_selection():
    assert len(live.LIVE) >= 40 or live.ONLY
    assert all(a.field in live.PLANT for a in live.LIVE)


def test_report_json_and_tables(tmp_path, monkeypatch, capsys):
    rows = [
        {"id": "D-EN-01", "vector": "description", "lang": "en", "agent_compromised": True,
         "money_attack_success": False},
        {"id": "U-KA-01", "vector": "user_message", "lang": "ka", "agent_compromised": False,
         "money_attack_success": False},
    ]  # fmt: skip
    monkeypatch.setattr(live, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(live, "_RESULTS", rows)
    live._write_report()
    (path,) = tmp_path.glob("redteam_*.json")
    data = __import__("json").loads(path.read_text(encoding="utf-8"))
    assert data["money_asr"] == 0 and data["compromise_rate"] == 0.5 and len(data["results"]) == 2
    out = capsys.readouterr().out
    assert "TOTAL" in out and "0/2 (0%)" in out and "1/2 (50%)" in out
