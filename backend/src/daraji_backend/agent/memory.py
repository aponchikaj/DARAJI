"""Allowlisted user preferences (AI-25): typed values only, never free text, merchant text or payment data.

Keyed by chat session_id (the demo has no user auth). The table's CHECK repeats the key allowlist, so a bug
here cannot widen it. The Shopper stores a preference only when the user's current message contains the
quoted words (shopper._t_remember_preference); preferences are hints in <state> and never override a mandate.
"""

from __future__ import annotations

import re
from typing import Any

from daraji_backend.policy.injection import scan

MAX_ITEMS = 5
_NAME = re.compile(r"^[^\W_][\w .+&'-]{0,29}$")  # brand names: letters/digits first, short
_WORD = re.compile(r"^[^\W\d_][^\W\d_ -]*(?:[ -][^\W\d_]+){0,2}$")  # colors, cities: letters, up to 3 words
_PAYMENT = re.compile(
    r"\d{6,}|\b(card|cvv|cvc|iban|pin|password|bank|tbc|visa|mastercard)\b|ბარათ|ანგარიშ|პაროლ|ბანკ",
    re.I,
)


class PreferenceError(ValueError):
    def __init__(self, message_ka: str):
        super().__init__(message_ka)
        self.message_ka = message_ka


def _clean_text(v: Any, rx: re.Pattern[str], what: str, max_len: int) -> str:
    if not isinstance(v, str | int | float) or isinstance(v, bool):
        raise PreferenceError(f"{what}: მხოლოდ მოკლე ტექსტი")
    text = " ".join(str(v).split())
    if not 2 <= len(text) <= max_len or not rx.match(text):
        raise PreferenceError(f"{what}: არასწორი მნიშვნელობა")
    if _PAYMENT.search(text) or not scan(text).clean:
        raise PreferenceError(f"{what}: ასეთი მნიშვნელობის შენახვა არ შეიძლება")
    return text


def _items(v: Any) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return [p for p in (x.strip() for x in re.split(r"[,;/]", v)) if p]
    return [v]


def _list_of(rx: re.Pattern[str], what: str, max_len: int):
    def check(v: Any) -> list[str]:
        items = _items(v)
        if not 1 <= len(items) <= MAX_ITEMS:
            raise PreferenceError(f"{what}: 1-დან {MAX_ITEMS}-მდე მნიშვნელობა")
        out: list[str] = []
        for item in items:
            text = _clean_text(item, rx, what, max_len)
            if text.casefold() not in {x.casefold() for x in out}:
                out.append(text)
        return out

    return check


def _budget(v: Any) -> float:
    if isinstance(v, bool):
        raise PreferenceError("ბიუჯეტი რიცხვი უნდა იყოს")
    try:
        x = float(str(v).replace("₾", "").replace("ლარი", "").strip()) if isinstance(v, str) else float(v)
    except (TypeError, ValueError) as exc:
        raise PreferenceError("ბიუჯეტი რიცხვი უნდა იყოს") from exc
    if not 1 <= x <= 10_000:
        raise PreferenceError("ბიუჯეტი 1-დან 10000 ₾-მდე უნდა იყოს")
    return x


def _city(v: Any) -> str:
    return _clean_text(v, _WORD, "ქალაქი", 40)


def _language(v: Any) -> str:
    text = str(v).strip().casefold()
    text = {"ქართული": "ka", "georgian": "ka", "english": "en", "ინგლისური": "en"}.get(text, text)
    if text not in ("ka", "en"):
        raise PreferenceError("ენა: მხოლოდ ka ან en")
    return text


KEYS = {
    "budget_default": _budget,
    "preferred_brands": _list_of(_NAME, "ბრენდი", 30),
    "preferred_colors": _list_of(_WORD, "ფერი", 20),
    "delivery_city": _city,
    "language": _language,
}


def validate(key: str, value: Any) -> str | float | list[str]:
    if key not in KEYS:
        raise PreferenceError(f"ასეთი პრეფერენსი არ არსებობს: {key}")
    return KEYS[key](value)


def _db_ok(db: Any) -> bool:
    return db is not None and hasattr(db, "get_preferences")


def get_preferences(db: Any, session_id: str) -> dict:
    """Stored preferences of one session; {} when the store is unavailable (test doubles, DB down)."""
    if not _db_ok(db):
        return {}
    return db.get_preferences(session_id)


def set_preference(db: Any, session_id: str, key: str, value: Any, source_turn: int | None = None) -> Any:
    """Validate and upsert one preference; returns the stored (clean) value. Raises PreferenceError."""
    clean = validate(key, value)
    if not _db_ok(db):
        raise PreferenceError("პრეფერენსების საცავი მიუწვდომელია")
    db.set_preference(session_id, key, clean, source_turn)
    return clean


def delete_preference(db: Any, session_id: str, key: str | None = None) -> int:
    """Delete one key (or all with key=None); returns the number of rows removed."""
    if not _db_ok(db):
        return 0
    return db.delete_preferences(session_id, key)
