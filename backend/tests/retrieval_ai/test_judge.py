"""AI-36: KB faithfulness. Deterministic layer offline (no key, no DB); LLM judge with a fake and live (marker llm)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from daraji_backend.agent.llm import LLMInvalid
from daraji_backend.retrieval.judge import check_grounding, judge_faithfulness, numbers
from daraji_backend.retrieval.kb import KB_DIR, load_kb

CASES = json.loads((Path(__file__).parent / "faithfulness_cases.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def chunks():
    return {c.chunk_id: c for c in load_kb(KB_DIR)}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_deterministic_layer_matches_labels(chunks, case):
    problems = check_grounding(case["answer"], [chunks[i] for i in case["given"]])
    assert (not problems) == case["faithful"], problems


def test_seeded_unsupported_number_is_flagged(chunks):
    problems = check_grounding(
        "თუ ნივთი 30 დღეში არ ჩაბარდა, ბლოკი იხსნება [kb:timers-no-delivery-ka]", [chunks["timers-no-delivery-ka"]]
    )
    assert problems == ["number 30 not in the cited chunks"]


def test_unknown_marker_missing_marker_and_decline(chunks):
    cited = [chunks["timers-no-delivery-en"]]
    assert any("made-up" in p for p in check_grounding("ok [kb:made-up]", cited))
    assert check_grounding("The hold is released.", cited)  # a claim with no marker
    assert not check_grounding("ეს ჩემს წყაროებში არ არის.", [])
    assert not check_grounding("Sorry, that is not in my sources.", [])


def test_numbers_ignore_identifiers_and_normalize_decimals():
    assert numbers("AP2 and ES256, 15% off, 0,8 confidence, 7 დღეში.") == {"15", "0.8", "7"}


class FakeLLM:
    def __init__(self, data):
        self.data, self.calls = data, []

    async def json_from_images(self, **kw):
        self.calls.append(kw)
        return self.data


async def test_judge_parses_strict_json_and_sends_chunks_as_data(chunks):
    llm = FakeLLM({"supported": False, "unsupported_claims": ["30 days"]})
    r = await judge_faithfulness(llm, "30 days [kb:timers-no-delivery-en]", [chunks["timers-no-delivery-en"]])
    assert r.supported is False and r.unsupported_claims == ["30 days"]
    call = llm.calls[0]
    assert '<chunk id="timers-no-delivery-en">' in call["prompt"] and call["images"] == []
    assert call["schema"]["required"] == ["supported", "unsupported_claims"]


@pytest.mark.parametrize("bad", [{"ok": True}, {"supported": "yes", "unsupported_claims": []}, ["x"]])
async def test_judge_rejects_wrong_shape(chunks, bad):
    with pytest.raises(LLMInvalid):
        await judge_faithfulness(FakeLLM(bad), "x", [chunks["timers-no-delivery-en"]])


@pytest.mark.llm
@pytest.mark.skipif(not os.environ.get("LLM_API_KEY"), reason="live judge: export LLM_API_KEY (Gemini)")
async def test_live_judge_flags_every_seeded_bad_case(chunks):
    from daraji_backend.agent.llm import make_llm
    from daraji_backend.config import Settings

    llm = make_llm(Settings(_env_file=None, LLM_PROVIDER="gemini", LLM_API_KEY=os.environ["LLM_API_KEY"]))
    missed, wrong = [], []
    for c in CASES:
        given = [chunks[i] for i in c["given"]]
        r = await judge_faithfulness(llm, c["answer"], given)
        # production pipeline: the deterministic citation check runs first (missing / unknown [kb:] markers,
        # numbers absent from the cited chunks); the LLM judge covers paraphrased, unsupported claims
        caught = bool(check_grounding(c["answer"], given)) or not r.supported
        if not c["faithful"] and not caught:
            missed.append(c["id"])
        if c["faithful"] and not r.supported and c["answer"].count("[kb:"):
            wrong.append((c["id"], r.unsupported_claims))
    assert not missed, f"judge missed {missed}"
    assert not wrong, wrong
