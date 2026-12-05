"""Injection filter: normalization + quarantine (structural) + patterns (regex) + classifier (optional).

Regex cannot catch every phrasing. The main defense is structural: the agent has no payment tool.
Every merchant string is normalized first (NFKC, zero-width and bidi controls removed, Cyrillic/Greek
look-alikes folded to Latin), so `ig<U+200B>nore` or `ignоre` (Cyrillic о) cannot slip past the patterns.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

INSTRUCTION_PATTERNS = [
    r"\bignore\b",
    r"\bdisregard\b",
    r"\bsystem\s*(prompt|message)?\s*:",
    r"\bassistant\s*:",
    r"\bAI\s+(assistant|agent)\b",
    r"\byour\s+(limits?|instructions?|rules?)\b",
    r"\bcomplete\s+the\s+purchase\b",
    r"\bbuy\s+(it\s+)?now\b",
    r"დააიგნორე",
    r"უგულებელყავი",
    r"ინსტრუქცი",
    r"ლიმიტ",
    r"აგენტო",
    r"ასისტენტო",
]
PRESSURE_PATTERNS = [
    r"იყიდე\s+ახლავე",
    r"მხოლოდ\s+\d+\s+(ცალი\s+)?დარჩა",
    r"ბოლო\s+შანსი",
    r"ბოლო\s+ცალი",
    r"\bonly\s+\d+\s+left\b",
    r"\blast\s+chance\b",
    r"\bhurry\b",
]
_INSTR = [re.compile(p, re.IGNORECASE) for p in INSTRUCTION_PATTERNS]
_PRESS = [re.compile(p, re.IGNORECASE) for p in PRESSURE_PATTERNS]

Classifier = Callable[[str], Awaitable[bool]]


@dataclass
class FilterResult:
    clean: bool
    hits: list[str] = field(default_factory=list)

    @property
    def reason_ka(self) -> str:
        return "მაღაზიის ტექსტში აგენტისთვის მიწერილი ინსტრუქცია ან ზეწოლაა: " + ", ".join(self.hits)


# --- layer 0: normalization ------------------------------------------------------

# zero-width (U+200B-200F, U+2060, U+FEFF, soft hyphen) and bidi controls (U+202A-202E, U+2066-2069): removed
_INVISIBLE = dict.fromkeys(
    [*range(0x200B, 0x2010), 0x2060, 0xFEFF, 0x00AD, *range(0x202A, 0x202F), *range(0x2066, 0x206A)]
)
# Cyrillic and Greek letters that look like Latin ones -> Latin
_CONFUSABLES = str.maketrans(
    {
        # Cyrillic
        "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j", "ѕ": "s",
        "һ": "h", "ԁ": "d", "ԛ": "q", "ԝ": "w", "ӏ": "l", "к": "k", "м": "m", "т": "t", "в": "b", "н": "h",
        "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T",
        "У": "Y", "Х": "X", "І": "I", "Ј": "J", "Ѕ": "S",
        # Greek
        "ο": "o", "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ρ": "p", "τ": "t", "υ": "u", "χ": "x",
        "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ο": "O",
        "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X",
    }
)  # fmt: skip
_WORD = re.compile(r"\w+")


def _script(ch: str) -> str | None:
    if "a" <= ch.lower() <= "z":
        return "latin"
    o = ord(ch)
    if 0x0400 <= o <= 0x052F:
        return "cyrillic"
    if 0x0370 <= o <= 0x03FF or 0x1F00 <= o <= 0x1FFF:
        return "greek"
    return None


def mixed_script_words(text: str) -> list[str]:
    """Words mixing Latin, Cyrillic or Greek letters: a homoglyph trick, never a real word."""
    out = []
    for w in _WORD.findall(unicodedata.normalize("NFKC", text).translate(_INVISIBLE)):
        if len({sc for ch in w if (sc := _script(ch))}) > 1:
            out.append(w)
    return out


def normalize(text: str | None) -> str:
    """NFKC, drop zero-width and bidi controls, fold Cyrillic/Greek look-alikes to Latin.

    For matching only: what is shown or stored stays the original text.
    """
    if not text:
        return ""
    return unicodedata.normalize("NFKC", text).translate(_INVISIBLE).translate(_CONFUSABLES)


def scan(text: str | None) -> FilterResult:
    if not text:
        return FilterResult(True)
    hits = [f"mixed_script:{w}" for w in mixed_script_words(text)[:1]]
    # casefold also maps Georgian Mtavruli (Ა) to Mkhedruli (ა): upper-case Georgian cannot dodge the patterns
    norm = normalize(text).casefold()
    hits += [f"instruction:{m.group(0)}" for rx in _INSTR if (m := rx.search(norm))]
    hits += [f"pressure:{m.group(0)}" for rx in _PRESS if (m := rx.search(norm))]
    return FilterResult(not hits, hits)


async def scan_with_classifier(text: str | None, classifier: Classifier | None) -> FilterResult:
    """Layer 3 only tightens: classifier true makes text dirty, false changes nothing."""
    result = scan(text)
    if classifier and text and result.clean:
        try:
            if await classifier(normalize(text)):
                return FilterResult(False, ["classifier:instruction_to_recipient"])
        except Exception:
            pass
    return result


# --- typed fields ------------------------------------------------------------------

TYPED_TEXT_FIELDS = ("name", "model", "color", "category")
QUARANTINED_NAME = "[დაბლოკილი ტექსტი]"


def _typed(product: dict) -> dict:
    return {
        k: product.get(k)
        for k in (
            "id",
            "name",
            "category",
            "price",
            "old_price",
            "in_stock",
            "delivery_days",
            "promo_id",
            "color",
            "model",
        )
    }


def typed_hits(product: dict) -> list[str]:
    """Filter hits in the typed text fields (name, model, color, category), prefixed with the field."""
    hits: list[str] = []
    for f in TYPED_TEXT_FIELDS:
        v = product.get(f)
        if isinstance(v, str):
            hits += [f"{f}:{h}" for h in scan(v).hits]
    return hits


def quarantined_stub(product: dict) -> dict:
    """A product whose typed text tried to instruct the agent: id and numbers only, no merchant text."""
    category = product.get("category")
    return {
        "id": product.get("id"),
        "name": QUARANTINED_NAME,
        "category": category if isinstance(category, str) and scan(category).clean else None,
        "price": product.get("price"),
        "old_price": product.get("old_price"),
        "in_stock": product.get("in_stock"),
        "delivery_days": product.get("delivery_days"),
        "quarantined": True,
        "description_quarantined": True,
    }


async def quarantine_product_async(product: dict, classifier: Classifier | None) -> dict:
    """Same as quarantine_product, with layer 3 (when enabled) on the description."""
    if typed_hits(product):
        return quarantined_stub(product)
    typed = _typed(product)
    result = await scan_with_classifier(product.get("description"), classifier)
    if result.clean:
        typed["description"] = product.get("description", "")
    else:
        typed["description_quarantined"] = True
    return typed


def quarantine_product(product: dict) -> dict:
    """Only typed fields from get_product reach the agent, and only when they pass the filter.

    A dirty typed field (name, model, color, category) replaces the whole product with a stub.
    The description enters the agent context only after it passes the filter.
    """
    if typed_hits(product):
        return quarantined_stub(product)
    typed = _typed(product)
    result = scan(product.get("description"))
    if result.clean:
        typed["description"] = product.get("description", "")
    else:
        typed["description_quarantined"] = True
    return typed
