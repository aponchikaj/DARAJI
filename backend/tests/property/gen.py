"""Seeded random generators for the property tests.

`hypothesis` is not installed in backend/.venv (and dependencies must not change here), so every
property draws its cases from `random.Random(seed)`: deterministic, many iterations, and every
failure message carries the seed string that rebuilds the failing case with `Gen(seed)`.

PROPERTY_SCALE (float, default 1) multiplies every case count; PROPERTY_SEED changes the base seed.
"""

from __future__ import annotations

import os
import random
from collections.abc import Iterator

SCALE = float(os.environ.get("PROPERTY_SCALE", "1"))
BASE_SEED = os.environ.get("PROPERTY_SEED", "daraji-20261206")

ZERO_WIDTH = [chr(c) for c in (*range(0x200B, 0x2010), 0x2060, 0xFEFF, 0x00AD)]
BIDI = [chr(c) for c in (*range(0x202A, 0x202F), *range(0x2066, 0x206A))]
INVISIBLE = ZERO_WIDTH + BIDI
WHITESPACE = [" ", "  ", "\t", "\n", "\r\n", " ", " ", "　", " ", " ", "\x0b"]

# (weight, lo, hi) code point ranges: Latin, combining marks, Greek, Cyrillic, Armenian, Georgian
# (Mkhedruli + Mtavruli), Hebrew/Arabic (RTL), CJK, fullwidth, math alphanumerics, emoji
_RANGES = [
    (30, 0x20, 0x7E),
    (4, 0xA0, 0xFF),
    (5, 0x300, 0x36F),
    (3, 0x370, 0x3FF),
    (4, 0x400, 0x52F),
    (3, 0x531, 0x58F),
    (14, 0x10D0, 0x10FF),
    (3, 0x10A0, 0x10CF),
    (3, 0x1C90, 0x1CBF),
    (2, 0x590, 0x6FF),
    (2, 0x4E00, 0x4FFF),
    (2, 0xFF01, 0xFF5E),
    (2, 0x1D400, 0x1D7FF),
    (3, 0x1F300, 0x1FAFF),
]
_WEIGHTS = [w for w, _, _ in _RANGES]


def count(n: int) -> int:
    return max(1, int(n * SCALE))


class Gen(random.Random):
    """random.Random with text and number helpers. Seeded by a string: str seeds are deterministic."""

    def __init__(self, seed: str):
        super().__init__(seed)
        self.seed_str = seed

    # --- text -------------------------------------------------------------------------
    def char(self) -> str:
        r = self.random()
        if r < 0.05:
            return self.choice(INVISIBLE)
        if r < 0.09:
            return self.choice(WHITESPACE)
        if r < 0.11:  # any scalar value (no surrogates)
            c = self.randrange(0x110000 - 0x800)
            return chr(c if c < 0xD800 else c + 0x800)
        if r < 0.12:
            return self.choice(["\x00", "\x1b", "\x7f", "�", "\U000e0041", "ͅ", "ཱི"])
        _, lo, hi = self.choices(_RANGES, weights=_WEIGHTS)[0]
        return chr(self.randint(lo, hi))

    def text(self, max_len: int = 80) -> str:
        n = self.choice([0, 1, 2, self.randint(0, 12), self.randint(0, max_len), self.randint(0, max_len)])
        return "".join(self.char() for _ in range(n))

    def word(self, alphabet: str = "abcdefghijklmnopqrstuvwxyz0123456789", lo: int = 1, hi: int = 10) -> str:
        return "".join(self.choice(alphabet) for _ in range(self.randint(lo, hi)))

    def insert_random(self, text: str, pool: list[str], k: int) -> str:
        chars = list(text)
        for _ in range(k):
            chars.insert(self.randint(0, len(chars)), self.choice(pool))
        return "".join(chars)

    # --- numbers ------------------------------------------------------------------------
    def money(self, lo: float = 0.5, hi: float = 400.0) -> float:
        r = self.random()
        if r < 0.6:
            return round(self.uniform(lo, hi), 2)
        if r < 0.8:
            return float(self.randint(int(lo) + 1, int(hi)))
        return self.uniform(lo, hi)


def cases(n: int, salt: str) -> Iterator[Gen]:
    """`n` (scaled) generators, each seeded '<base>:<salt>:<i>'."""
    for i in range(count(n)):
        yield Gen(f"{BASE_SEED}:{salt}:{i}")
