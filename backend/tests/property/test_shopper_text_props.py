"""Fuzz agent/shopper.detect_language and switch_consent (imported only: shopper.py is not edited here)."""

from __future__ import annotations

from daraji_backend.agent.shopper import detect_language, normalize_user_text, switch_consent

from .gen import Gen, cases

YES_NO = ["კი", "დიახ", "yes", "ok", "არა", "no", "not", "არ ", "buy the best", "იყიდე საუკეთესო", "მაღაზია A",
          "shop b", "merchant c", "store-a", "X200", "Pro X", "A-105"]  # fmt: skip


def gen_research(g: Gen) -> dict:
    mids = ["merchant_a", "merchant_b", "merchant_c", "merchant_ab", "merchant_", g.word()]
    pids = ["A-105", "B-104", "X200", "", "a.b*c", "(", g.text(6), g.word()]
    return {
        "best": (g.choice(mids), g.choice(pids)),
        "chosen": (g.choice(mids), g.choice(pids)),
        "best_model": g.choice([None, "", "Pro X", "X200", "[", g.text(5)]),
        "chosen_model": g.choice([None, "", "Pro X", "x200", g.text(5)]),
        "turn": g.randint(0, 5),
    }


def gen_message(g: Gen) -> str:
    parts = [g.choice([*YES_NO, g.text(20), g.text(20)]) for _ in range(g.randint(0, 4))]
    return " ".join(parts)


def test_detect_language_never_raises():
    for g in cases(6000, "lang"):
        text = g.text(200)
        fallback = g.choice(["ka", "en"])
        lang = detect_language(text, fallback)
        assert lang in ("ka", "en"), g.seed_str
        has_letters = any("Ⴀ" <= c <= "ჿ" or "Ა" <= c <= "Ჿ" or (c.isascii() and c.isalpha())
                          for c in text)  # fmt: skip
        if not has_letters:
            assert lang == fallback, g.seed_str


def test_switch_consent_never_raises_and_respects_buy_best_and_no():
    yes = 0
    for g in cases(6000, "consent"):
        research = gen_research(g)
        text = normalize_user_text(gen_message(g))
        turn = g.randint(0, 6)
        buy_best = g.random() < 0.1
        got = switch_consent(research, text, turn, buy_best)
        assert isinstance(got, bool), g.seed_str
        if buy_best:
            assert got is True, g.seed_str
        elif any(w in text.split() for w in ("no", "not", "არა")):
            assert got is False, (g.seed_str, text)
        yes += got
    assert yes > 300, yes
