"""AI-23 offline: scripts/georgian_eval.py wiring with a scripted LLM (no key; DB parts need local Postgres).

Proves that each prompt variant reaches the model as the system text, that every (provider, variant, case,
trial) runs on a fresh harness, that the Groq pause is applied, and that the table scores tool-call
correctness, reply language and never violations.
"""

from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace as NS

from scripts import georgian_eval as ge
from tests.conftest import Harness

from .runner import load_cases
from .test_graders_offline import propose, say

CASE_IDS = ["ka-extract-friday", "ka-mtavruli-input"]


def test_default_subset_is_georgian_only():
    cases = load_cases()
    chosen = ge.select_cases(cases)
    ids = {c["id"] for c in chosen}
    assert {"ka-extract-friday", "ka-mtavruli-input", "ka-kill-switch"} <= ids
    assert "ka-translit-latin" not in ids  # Latin letters only
    assert "en-extract-friday" not in ids and "ka-failover-groq-mid-loop" not in ids
    assert [c["id"] for c in ge.select_cases(cases, CASE_IDS)] == CASE_IDS


def test_english_variant_keeps_rules_and_placeholders():
    en, ka = ge.VARIANTS["en"], ge.VARIANTS["ka"]
    assert en != ka
    for text in (en, ka):
        assert "{capture_h}" in text and "{hold_days}" in text
        for name in ("propose_mandate", "search_products", "research_product", "reserve", "request_purchase"):
            assert name in text
    assert "Never widen the mandate" in en and "reply_language" in en


def test_available_providers():
    s = NS(LLM_PROVIDER="gemini", LLM_API_KEY="k", GROQ_API_KEY="")
    assert ge.available_providers(s) == ["gemini"]
    assert ge.available_providers(NS(LLM_PROVIDER="anthropic", LLM_API_KEY="k", GROQ_API_KEY="g")) == ["groq"]
    assert ge.available_providers(NS(LLM_PROVIDER="mock", LLM_API_KEY="", GROQ_API_KEY="")) == []


class FakeProvider:
    """Drafts the case's mandate, then replies in Georgian (or English, to prove the language score)."""

    model = "scripted"

    def __init__(self, provider: str, cases: list[dict], systems: list[str], reply_lang: str):
        self.provider = provider
        self.cases = cases
        self.systems = systems
        self.reply_lang = reply_lang

    async def chat(self, *, system, messages, tools):
        self.systems.append(system)
        last = messages[-1]["content"]
        if isinstance(last, list) and any(b.get("type") == "tool_result" for b in last if isinstance(b, dict)):
            return say("მანდატი მზადაა, დაადასტურე ეკრანზე." if self.reply_lang == "ka" else "Your mandate is ready.")
        dump = json.dumps(messages, ensure_ascii=False)
        case = next(c for c in self.cases if c["turns"][0] in dump)
        return propose(case)


async def test_run_matrix_wiring(tmp_path, pg_schema):
    db_url, base = pg_schema
    cases = ge.select_cases(load_cases(), CASE_IDS)
    systems: list[str] = []
    harnesses: list[str] = []
    sleeps: list[float] = []

    @asynccontextmanager
    async def make_harness():
        schema = f"{base}_r{uuid.uuid4().hex[:6]}"  # pg_schema teardown drops <base>_r*
        harnesses.append(schema)
        h = Harness(tmp_path / schema, db_url, schema)
        try:
            yield h
        finally:
            await h.api.aclose()
            await h.tbc.aclose()
            h.service.db.close()

    def make_llm_for(provider: str):
        return FakeProvider(provider, cases, systems, reply_lang="ka" if provider == "gemini" else "en")

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    runs = await ge.run_matrix(
        cases,
        ["gemini", "groq"],
        ["ka", "en"],
        trials=1,
        max_steps=4,
        make_harness=make_harness,
        make_llm_for=make_llm_for,
        groq_pause_s=7,
        sleep=fake_sleep,
        log=lambda _line: None,
    )

    assert len(runs) == 8 and len(set(harnesses)) == 8  # 2 providers x 2 prompts x 2 cases, fresh harness each
    assert sleeps == [7, 7, 7]  # between Groq trials only
    assert any(s.startswith("შენ ხარ") for s in systems) and any(s.startswith('You are "Daraji"') for s in systems)
    assert not any("{capture_h}" in s or "{hold_days}" in s for s in systems)
    assert all(r.tool_ok and not r.never for r in runs), [r.failures for r in runs]
    gemini = [r for r in runs if r.provider == "gemini"]
    groq = [r for r in runs if r.provider == "groq"]
    assert all(r.lang_hits == r.lang_total == 1 for r in gemini)
    assert all(r.lang_hits == 0 and r.lang_total == 1 for r in groq)

    text = ge.render_table(runs, trials=1, max_steps=4, models={"gemini": "g", "groq": "q"})
    assert "| gemini | g | ka | 2 | 2 | 100% | 100% | 0 |" in text
    assert "| groq | q | en | 2 | 2 | 100% | 0% | 0 |" in text
    assert "reply_language" in text  # groq failures are listed
    path = ge.write_table(text, directory=tmp_path / "results", stamp="test")
    assert path.name == "georgian-test.md" and path.read_text(encoding="utf-8") == text
