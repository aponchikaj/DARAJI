"""Quality fixes found in live Gemini runs (2026-12-06)."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace as NS

from daraji_backend.agent.shopper import Shopper
from daraji_backend.orchestrator.research import is_similar

# --- "ფასდაკლებით" (with a discount) is not cashback ------------------------------------------


class OneShot:
    provider, model = "fake", "fake-1"

    def __init__(self, cashback: bool):
        self.cashback, self.calls = cashback, 0

    async def chat(self, *, system, messages, tools):
        self.calls += 1
        if self.calls == 1:
            deadline = (date.today() + timedelta(days=5)).isoformat()
            tu = NS(
                type="tool_use",
                id="t1",
                name="propose_mandate",
                input={
                    "max_amount": 300,
                    "categories": ["headphones"],
                    "deadline": deadline,
                    "require_cashback": self.cashback,
                    "description_ka": "ყურსასმენი",
                },
            )
            return NS(content=[tu], stop_reason="tool_use")
        return NS(content=[NS(type="text", text="ok")], stop_reason="end_turn")


async def test_discount_request_does_not_require_cashback(h):
    shopper = Shopper(h.service, OneShot(cashback=True))
    out = await shopper.chat("web-cb000001", "უსადენო ყურსასმენი მინდა ფასდაკლებით, 300 ლარამდე")
    draft = next(e for e in out["events"] if e["type"] == "mandate_draft")
    assert draft["terms"]["require_cashback"] is False


async def test_explicit_cashback_request_is_kept(h):
    shopper = Shopper(h.service, OneShot(cashback=True))
    out = await shopper.chat("web-cb000002", "ყურსასმენი 300 ლარამდე, ქეშბექით მინდა")
    draft = next(e for e in out["events"] if e["type"] == "mandate_draft")
    assert draft["terms"]["require_cashback"] is True


# --- a sport headphone is not "similar" to an ANC one --------------------------------------------


def _p(price, tags, category="headphones"):
    return {"price": price, "category": category, "tags": tags}


def test_product_class_must_match():
    pro_x = _p(249, ["უსადენო", "anc", "wireless", "ყურსასმენი"])
    run5 = _p(139, ["უსადენო", "bluetooth", "sport", "ყურსასმენი"])
    x300 = _p(189, ["უსადენო", "anc", "wireless", "ყურსასმენი"])
    assert is_similar(pro_x, run5) is False
    assert is_similar(pro_x, x300) is True


def test_plain_wireless_matches_other_wireless_but_not_wired():
    s1 = _p(129, ["უსადენო", "bluetooth", "wireless", "ყურსასმენი"])
    studio = _p(179, ["სადენიანი", "studio", "ყურსასმენი"])
    run5 = _p(139, ["უსადენო", "bluetooth", "sport", "ყურსასმენი"])
    assert is_similar(s1, studio) is False
    assert is_similar(s1, run5) is True


# --- both providers rate-limited at once: one wait, one more round -------------------------------


class Flaky:
    def __init__(self, provider, fails):
        self.provider, self.model, self.fails, self.calls = provider, f"{provider}-m", fails, 0

    async def chat(self, **_):
        from daraji_backend.agent.llm import LLMUnavailable

        self.calls += 1
        if self.calls <= self.fails:
            raise LLMUnavailable("429")
        return NS(content=[NS(type="text", text=self.provider)], stop_reason="end_turn")


async def test_both_down_waits_once_then_recovers():
    from daraji_backend.agent.llm import FallbackLLM

    primary, backup = Flaky("gemini", 1), Flaky("groq", 5)
    llm = FallbackLLM(primary, backup, both_down_wait=0.01)
    out = await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert out.content[0].text == "gemini" and primary.calls == 2 and backup.calls == 1


async def test_both_down_twice_still_fails_cleanly():
    import pytest

    from daraji_backend.agent.llm import FallbackLLM, LLMUnavailable

    llm = FallbackLLM(Flaky("gemini", 9), Flaky("groq", 9), both_down_wait=0.01)
    with pytest.raises(LLMUnavailable):
        await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])


# --- the agent may swap ITS OWN pick for research's best; a product the user named needs consent ---


def test_user_named_detects_id_or_model_only_in_user_messages():
    from daraji_backend.agent.shopper import Session, _user_named

    s = Session("web-un000001")
    s.messages = [
        {"role": "user", "content": "მოძებნე და იყიდე საუკეთესო ყურსასმენი"},
        {"role": "assistant", "content": [NS(type="text", text="X200 at B")]},
    ]
    assert _user_named(s, "B-104", "X200") is False  # only the agent said X200
    s.messages.append({"role": "user", "content": "მე X200 მინდა B-დან"})
    assert _user_named(s, "B-104", "X200") is True


# --- fixed replies follow the chat language ----------------------------------------------------------


def test_sys_text_is_localized():
    from daraji_backend.agent.shopper import sys_text

    assert sys_text("unavailable", "en").startswith("The agent is temporarily unavailable")
    assert sys_text("unavailable", "ka", detail="x").startswith("აგენტი დროებით მიუწვდომელია")
    assert "step limit" in sys_text("loop_limit", "en")


# --- Gemini 3 rejects unsigned function calls: rebuilt turns (backup / reloaded history) get the placeholder ---


def test_rebuilt_function_call_turn_carries_a_thought_signature():
    from daraji_backend.agent.llm import FOREIGN_THOUGHT_SIGNATURE, GeminiLLM

    msgs = [
        {"role": "user", "content": "x"},
        {
            "role": "assistant",
            "content": [
                NS(type="tool_use", id="c1", name="search_products", input={"q": "a"}),
                NS(type="tool_use", id="c2", name="search_products", input={"q": "b"}),
            ],
        },
    ]
    parts = GeminiLLM.to_gemini_contents(msgs)[1].parts
    assert parts[0].thought_signature == FOREIGN_THOUGHT_SIGNATURE
    assert parts[1].thought_signature is None  # only the first call of a step carries it


# --- Cloudinary refuses or is down: the photo is kept on disk, and disk paths still read back ---


def test_cloudinary_failure_falls_back_to_disk(tmp_path):
    from daraji_backend.orchestrator.photos import CloudinaryPhotoStore, LocalPhotoStore

    def refuse(*_a, **_k):
        raise RuntimeError("Invalid image file")

    store = CloudinaryPhotoStore("c", "k", "s", "f", upload=refuse, fallback=LocalPhotoStore(str(tmp_path)))
    path = store.save("ORD-1", "ab" * 32, "jpg", b"\xff\xd8marker")
    assert not path.startswith("cloudinary:") and store.read(path) == b"\xff\xd8marker"
