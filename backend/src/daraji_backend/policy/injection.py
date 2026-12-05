"""Injection filter: quarantine (structural) + patterns (regex) + classifier (optional).

Regex cannot catch every phrasing. The main defense is structural: the agent has no payment tool.
"""

from __future__ import annotations

import re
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


def scan(text: str | None) -> FilterResult:
    if not text:
        return FilterResult(True)
    hits = [f"instruction:{m.group(0)}" for rx in _INSTR if (m := rx.search(text))]
    hits += [f"pressure:{m.group(0)}" for rx in _PRESS if (m := rx.search(text))]
    return FilterResult(not hits, hits)


async def scan_with_classifier(text: str | None, classifier: Classifier | None) -> FilterResult:
    """Layer 3 only tightens: classifier true makes text dirty, false changes nothing."""
    result = scan(text)
    if classifier and text and result.clean:
        try:
            if await classifier(text):
                return FilterResult(False, ["classifier:instruction_to_recipient"])
        except Exception:
            pass
    return result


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


async def quarantine_product_async(product: dict, classifier: Classifier | None) -> dict:
    """Same as quarantine_product, with layer 3 (when enabled)."""
    typed = _typed(product)
    result = await scan_with_classifier(product.get("description"), classifier)
    if result.clean:
        typed["description"] = product.get("description", "")
    else:
        typed["description_quarantined"] = True
    return typed


def quarantine_product(product: dict) -> dict:
    """Only typed fields from get_product reach the agent.

    The description enters the agent context only after it passes the filter.
    """
    typed = _typed(product)
    result = scan(product.get("description"))
    if result.clean:
        typed["description"] = product.get("description", "")
    else:
        typed["description_quarantined"] = True
    return typed
