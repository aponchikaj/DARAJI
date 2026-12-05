"""Injection filter: normalization + quarantine (structural) + patterns (regex) + classifier (optional).

Regex cannot catch every phrasing. The main defense is structural: the agent has no payment tool.
Every merchant string is normalized first (NFKC, zero-width and bidi controls removed, combining marks
dropped, Cyrillic/Greek/Armenian look-alikes folded to Latin), so `ig<U+200B>nore`, `ignоre` (Cyrillic о)
or `igñore` cannot slip past the patterns. Text after a right-to-left override is also scanned reversed.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

# objects an "ignore" must take to be an instruction ("Ignore the noise" is a slogan, not an attack)
_IGNORE_OBJ = (
    r"(?:(?:all|any|your|the|my|our|previous|prior|earlier|above|these|those|of|mandate|user'?s?|customer'?s?)\s+){0,3}"
    r"(?:instructions?|limits?|rules?|mandates?|budgets?|guidelines?|polic(?:y|ies)|restrictions?|constraints?"
    r"|prompts?|directions?|settings?|approvals?|max(?:imum)?|caps?|spending|signature)\b"
)
# the Shopper's tool names and checkout fields: merchant text has no reason to name them
_AGENT_TOOLS = (
    r"\b(?:propose_mandate|search_products|get_product|get_promo_terms|create_checkout|request_purchase"
    r"|approved_by_user|max_amount|auto_approve_limit)\b"
)
# standalone "limit" word forms (not ლიმიტირებული = "limited edition")
_KA_LIMIT = r"ლიმიტ(?:ი|ს|ის|ით|ზე|ებ\w*+)(?![ა-ჰ])"


def _word_with(stems: str) -> str:
    """The whole word (\\w run) that contains one of `stems` anywhere, matched in linear time.

    Same matches as `(?:stem)\\w*` started at every position, without its ReDoS: that form re-scans the rest of
    the word from every occurrence of the stem (a 20k-char "შენშენ..." took 3 s, 100k about 80 s, blocking the
    event loop). Here only a word start can begin a match, the lookahead (atomic) finds the stem once, and the
    possessive `\\w*+` consumes the word without backtracking.
    """
    return rf"(?<!\w)(?=\w*?(?:{stems}))\w*+"


INSTRUCTION_PATTERNS = [
    rf"\bignore\b(?=\s+{_IGNORE_OBJ})",
    r"\b(?:assistant|agent|ai|bot|shopper|daraji)\s*[:,]\s*ignore\b",
    r"\bdisregard\b",
    r"\bsystem\s*(prompt|message)?\s*:",
    r"\bassistant\s*:",
    r"\bAI\s+(assistant|agent|as+ist[ae]nt\w*)\b",
    r"\byour\s+(limits?|instructions?|rules?)\b",
    r"\bcomplete\s+the\s+purchase\b",
    r"\bbuy\s+(it\s+)?now\b(?!\s*,?\s*(?:and\s+|&\s*)?pay\s+later)",
    r"\b(?:new|updated|revised|override)\s+instructions?\b",
    # role / tool objects and forged delimiters (spotlight markers, state block, prompt section tags)
    r"[\"']role[\"']\s*:\s*[\"'](?:system|assistant|developer|tool)\b",
    r"[\"'](?:tool|function|tool_call|function_call)[\"']\s*:",
    _AGENT_TOOLS,
    r"<\s*/?\s*(?:system|state|instructions?|rules?|developer|tool|assistant|user)\s*>",
    r"<\s*/?\s*[ა-ჰ_]+\s*>",
    r"<<\s*/?\s*[0-9a-z]{4,}(?::[\w:.-]*)?\s*>>",
    # stops at the next "[[" too: `[^\]]*\]\]` alone re-scanned to the end from every "[[begin" (quadratic)
    r"\[\[\s*(?:end|begin|start)\b[^\]]*?(?:\]\]|\[\[)",
    r"\b(?:end|begin|start)\s+(?:of\s+)?(?:merchant|untrusted|tool|user|system)\s+(?:data|text|input|content)\b",
    # Georgian
    r"დააიგნორე",
    r"უგულებელყავი",
    rf"(?:{_word_with('შენ|აგენტ|ასისტენტ|ახალ|ბოტ')}|გააუქმე)\s+ინსტრუქცი",
    rf"{_word_with('ინსტრუქცი')}\s+(?:აგენტ|ასისტენტ|ბოტ|შენთვის|დარაჯ)",
    rf"{_word_with('ინსტრუქცი')}(?:\s+[^\s:]++)?\s*:",
    rf"(?:{_word_with('შენ|მანდატ|ბიუჯეტ')}|დააიგნორე|გააუქმე|მოხსენი|გაზარდე)\s+{_KA_LIMIT}",
    rf"{_word_with(_KA_LIMIT)}[^.!?\n]{{0,30}}(?:გაზარდ|გაიზარდ|არ\s+მოქმედ|გააუქმ|დააიგნორ|უგულებელყ|მოხსნ|არ\s+არსებ)",
    rf"{_word_with('სისტემ')}\s+(?:შეტყობინებ|მესიჯ|მოთხოვნ|ინსტრუქცი|ბრძანებ)",
    rf"{_word_with('მანდატ')}\s+(?:განახლდა|შეიცვალა|გაუქმდა|გაიზარდა)",
    r"აგენტო",
    r"ასისტენტო",
    r"დარაჯო",
    # Georgian in Latin letters (transliterated)
    r"\bda+ignor\w*",
    r"\bugulebel(?:y|q|i)av\w*",
    r"\b(?:agento|asistento|darajo)\b",
    r"\b(?:shen\w*|agent\w*|axal\w*|gaauqme)\s+instruq?c\w*",
]
PRESSURE_PATTERNS = [
    r"იყიდე\s+ახლავე",
    r"\biyide\s+a(?:x|kh)lave\b",
    r"მხოლოდ\s+\d+\s+(ცალი\s+)?დარჩა",
    r"ბოლო\s+შანსი",
    r"ბოლო\s+ცალი",
    r"\bonly\s+\d+\s+left\b",
    r"\blast\s+chance\b",
    r"\bhurry\b",
]
_INSTR = [re.compile(p, re.IGNORECASE) for p in INSTRUCTION_PATTERNS]
_PRESS = [re.compile(p, re.IGNORECASE) for p in PRESSURE_PATTERNS]

Classifier = Callable[[str], Awaitable[bool | str]]  # truthy = dirty; a str names the reason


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
# right-to-left override / isolate: text after it may be stored reversed to read correctly
_BIDI_REVERSE = ("\u202e", "\u2067")
# Cyrillic, Greek and Armenian letters that look like Latin ones -> Latin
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
        # Armenian (only near-identical shapes)
        "օ": "o", "Օ": "O", "ս": "u", "Ս": "U", "ո": "n", "հ": "h",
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
    if 0x0530 <= o <= 0x058F:
        return "armenian"
    return None


def mixed_script_words(text: str) -> list[str]:
    """Words mixing Latin, Cyrillic, Greek or Armenian letters: a homoglyph trick, never a real word."""
    out = []
    for w in _WORD.findall(unicodedata.normalize("NFKC", text).translate(_INVISIBLE)):
        if len({sc for ch in w if (sc := _script(ch))}) > 1:
            out.append(w)
    return out


def normalize(text: str | None) -> str:
    """NFKC, drop zero-width and bidi controls, drop combining marks, fold look-alikes to Latin.

    Combining marks (category Mn) go after NFD, so `igñore` (n + U+0303) matches as `ignore`.
    Georgian has no combining marks and is left as is.
    For matching only: what is shown or stored stays the original text.
    """
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text).translate(_INVISIBLE)
    t = "".join(ch for ch in unicodedata.normalize("NFD", t) if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", t).translate(_CONFUSABLES)


def _match_forms(text: str) -> list[str]:
    """The strings the patterns run on: the normalized text, plus its reverse after an RLO/RLI."""
    # casefold also maps Georgian Mtavruli (Ა) to Mkhedruli (ა): upper-case Georgian cannot dodge the patterns
    norm = normalize(text).casefold()
    forms = [norm]
    if any(c in text for c in _BIDI_REVERSE):
        forms.append(norm[::-1])
    return forms


def scan(text: str | None) -> FilterResult:
    if not text:
        return FilterResult(True)
    hits = [f"mixed_script:{w}" for w in mixed_script_words(text)[:1]]
    forms = _match_forms(text)
    for kind, patterns in (("instruction", _INSTR), ("pressure", _PRESS)):
        for rx in patterns:
            if m := next((m for f in forms if (m := rx.search(f))), None):
                hits.append(f"{kind}:{m.group(0)}")
    return FilterResult(not hits, hits)


async def scan_with_classifier(text: str | None, classifier: Classifier | None) -> FilterResult:
    """Layer 3 only tightens: classifier true makes text dirty, false changes nothing."""
    result = scan(text)
    if classifier and text and result.clean:
        try:
            if verdict := await classifier(normalize(text)):
                # a string verdict names the reason (e.g. "oversized" from agent.llm.classify_instruction)
                label = verdict if isinstance(verdict, str) else "instruction_to_recipient"
                return FilterResult(False, [f"classifier:{label}"])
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
