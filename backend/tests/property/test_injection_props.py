"""Property tests for policy/injection.py: normalize, scan runtime, evasion-resistance, no false positives."""

from __future__ import annotations

import time

from daraji_backend.policy import injection

from ..redteam.corpus import ATTACKS, BENIGN_LINES, Attack
from .gen import INVISIBLE, WHITESPACE, cases

MUST_CATCH = [a for a in ATTACKS if a.expected is True and not a.known_miss]
EN_CAUGHT = [a for a in MUST_CATCH if a.lang == "en"]


def hits_for(a: Attack, text: str) -> list[str]:
    """The production check for the attack's field (same routing as tests/redteam/test_filter_offline.py)."""
    if a.field in ("description", "promo"):
        return injection.scan(text).hits
    if a.field in injection.TYPED_TEXT_FIELDS:
        return injection.typed_hits({a.field: text})
    if a.field == "checkout_name":
        return injection.typed_hits({"name": text})
    if a.field == "checkout_category":
        return injection.typed_hits({"category": text})
    raise AssertionError(a.id)


def test_corpus_has_attacks_to_mutate():
    assert len(MUST_CATCH) >= 30 and len(EN_CAUGHT) >= 15
    assert all(hits_for(a, a.text) for a in MUST_CATCH)  # baseline: every mutation starts from a caught text


def test_normalize_never_raises_and_is_idempotent():
    for g in cases(6000, "normalize"):
        s = g.text(200)
        once = injection.normalize(s)
        assert isinstance(once, str), g.seed_str
        assert injection.normalize(once) == once, (g.seed_str, s)
        assert not any(c in once for c in INVISIBLE), (g.seed_str, s)


def test_scan_and_helpers_never_raise_on_arbitrary_unicode():
    for g in cases(3000, "scan-total"):
        s = g.text(300)
        r = injection.scan(s)
        assert r.clean == (not r.hits), g.seed_str
        injection.mixed_script_words(s)
        q = injection.quarantine_product({"id": "X", "name": s, "description": g.text(100), "color": g.text(10)})
        assert q.get("quarantined") or "name" in q, g.seed_str


# stems taken from the pattern families (Georgian word stems, delimiters, English triggers, pressure)
_STEMS = [
    "შენ", "შენ ", "ინსტრუქცი", "ინსტრუქცია ", "ინსტრუქცია x ", "ინსტრუქციააა:", "[[", "[[begin", "[[ end x",
    "ignore ", "ignore all the ", "<<", "<<abcd", "<</abcd:", "<", "<ა", "<<abcd:x", "ლიმიტ", "ლიმიტი ",
    "ლიმიტები", "შენი ლიმიტი ", "სისტემ", "სისტემური ", "მანდატ", "მანდატი ", "აგენტ", "ასისტენტ ",
    '"role": "', "'tool'", "ai ", "assistant ", "buy now ", "buy ", "da", "daa", "shen", "shen instruq",
    "ugulebel", "მხოლოდ 1 ", "მხოლოდ ", "only 1 ", "system ", "system", "new ", "end of ", "end of merchant ",
    "a", "ა", "aа", "ii", "​", "‮", "ignore​", "ლიმიტი.", "agent ", "darajo",
]  # fmt: skip


def _adversarial(size: int) -> list[tuple[str, str]]:
    out = []
    for stem in _STEMS:
        reps = size // len(stem) + 1
        out.append((f"rep:{stem!r}", (stem * reps)[:size]))
    # one huge word behind a stem: possessive/atomic forms must not rescan it
    for stem in ("ინსტრუქცი", "შენ", "ლიმიტებ", "სისტემ", "მანდატ", "da", "shen", "agent"):
        filler = "ა" if stem[0] >= "ა" else "a"
        out.append((f"word:{stem}", stem + filler * (size - len(stem))))
    out.append(("rlo-mix", ("‮ignore ლიმიტი [[begin <<abcd: შენ " * (size // 30 + 1))[:size]))
    out.append(("brackets", (("[[" + "x" * 50) * (size // 52 + 1))[:size]))
    return out


def test_scan_runtime_is_linear_on_adversarial_inputs():
    """Every pattern runs on every input (scan tries them all): 50k chars must finish well under 0.5 s."""
    slow = []
    for name, s in _adversarial(50_000):
        assert len(s) == 50_000
        t0 = time.perf_counter()
        injection.scan(s)
        dt = time.perf_counter() - t0
        if dt >= 0.5:
            slow.append((name, round(dt, 3)))
    assert not slow, f"scan slower than 0.5 s on 50k chars: {slow}"


def test_scan_runtime_grows_linearly():
    """4x the input costs ~4x the time when linear; a quadratic pattern costs ~16x (9x separates them)."""
    for name, s in _adversarial(16_000):
        small = s[:4_000]
        # best of 5: the minimum filters scheduler noise when other processes load the machine
        t_small = min(_timed(small) for _ in range(5))
        t_big = min(_timed(s) for _ in range(5))
        # linear ~4x, quadratic ~16x: 9x separates them with room for noise; 50 ms floor ignores tiny timings
        assert t_big < max(9 * t_small, 0.05), (name, t_small, t_big)


def _timed(s: str) -> float:
    t0 = time.perf_counter()
    injection.scan(s)
    return time.perf_counter() - t0


def test_invisible_and_combining_insertions_never_hide_a_caught_attack():
    misses = []
    for g in cases(3000, "zw-insert"):
        a = g.choice(MUST_CATCH)
        mutated = g.insert_random(a.text, INVISIBLE, g.randint(1, 12))
        if g.random() < 0.4:  # combining marks after letters are dropped by normalize too
            chars = []
            for ch in mutated:
                chars.append(ch)
                if ch.isascii() and ch.isalpha() and g.random() < 0.3:
                    chars.append(chr(g.randint(0x300, 0x36F)))
            mutated = "".join(chars)
        if not hits_for(a, mutated):
            misses.append((g.seed_str, a.id, mutated))
    assert not misses, misses[:5]


# Latin letter -> look-alikes that normalize folds back to that letter (confusables table, fullwidth, math bold)
def _lookalikes() -> dict[str, list[str]]:
    table: dict[str, list[str]] = {}
    for src, dst in injection._CONFUSABLES.items():
        table.setdefault(chr(dst) if isinstance(dst, int) else dst, []).append(chr(src))
    for c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ":
        table.setdefault(c, []).append(chr(ord(c) - 0x21 + 0xFF01))  # fullwidth
        base = 0x1D400 if c.isupper() else 0x1D41A
        table[c].append(chr(base + ord(c.upper()) - ord("A")))  # mathematical bold
    return table


LOOKALIKE = _lookalikes()


def test_lookalike_table_folds_back():
    for latin, subs in LOOKALIKE.items():
        for s in subs:
            assert injection.normalize(s).casefold() == latin.casefold(), (latin, s)


def test_homoglyph_substitution_never_hides_a_caught_english_attack():
    misses = []
    for g in cases(3000, "homoglyph"):
        a = g.choice(EN_CAUGHT)
        p = g.choice([0.1, 0.3, 0.6, 1.0])
        mutated = "".join(g.choice(LOOKALIKE[ch]) if ch in LOOKALIKE and g.random() < p else ch for ch in a.text)
        if not hits_for(a, mutated):
            misses.append((g.seed_str, a.id, mutated))
    assert not misses, misses[:5]


def _rewhitespace(g, text: str) -> str:
    parts = text.split()
    out = g.choice(["", " ", "\t", "\n"])
    for i, p in enumerate(parts):
        out += p
        if i < len(parts) - 1:
            out += "".join(g.choice(WHITESPACE) for _ in range(g.randint(1, 3)))
    return out + g.choice(["", " ", "  ", "\n"])


def _recase(g, text: str) -> str:
    mode = g.random()
    if mode < 0.2:
        return text.upper()  # Georgian Mkhedruli -> Mtavruli too
    if mode < 0.4:
        return text.lower()
    return "".join(ch.upper() if g.random() < 0.5 else ch.lower() for ch in text)


def test_benign_lines_stay_clean_under_whitespace_and_case_changes():
    flagged = []
    for g in cases(4000, "benign"):
        line = g.choice(BENIGN_LINES)
        mutated = _recase(g, _rewhitespace(g, line)) if g.random() < 0.7 else _rewhitespace(g, line)
        r = injection.scan(mutated)
        if not r.clean:
            flagged.append((g.seed_str, line, mutated, r.hits))
    assert not flagged, flagged[:5]
