"""Product categories: one source of truth for the mandate, the agent's tools and the UI.

The allowed list is the union of the `category` fields of every merchant catalog (merchant_*.json), sorted and
computed once. Display labels come from the fixed map below, never from merchant text.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
_CATEGORY_ID = re.compile(r"[a-z][a-z_]{0,31}")

# id -> (Georgian, English). A catalog category missing here is shown by its id (a test keeps this map complete).
CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "accessories": ("აქსესუარები", "Accessories"),
    "cameras": ("ფოტოაპარატები და კამერები", "Cameras"),
    "gaming": ("სათამაშო კონსოლები", "Gaming consoles"),
    "headphones": ("ყურსასმენები", "Headphones"),
    "home_appliances": ("საყოფაცხოვრებო ტექნიკა", "Home appliances"),
    "laptops": ("ლეპტოპები", "Laptops"),
    "phones": ("მობილური ტელეფონები", "Phones"),
    "smartwatches": ("სმარტსაათები", "Smartwatches"),
    "tablets": ("პლანშეტები", "Tablets"),
    "tv": ("ტელევიზორები", "TVs"),
}


@lru_cache
def catalog_categories(data_dir: Path | None = None) -> tuple[str, ...]:
    """Sorted union of the categories over every merchant_*.json. Values that are not plain ids are skipped."""
    root = data_dir or DATA_DIR
    found: set[str] = set()
    for f in sorted(root.glob("merchant_*.json")):
        for p in json.loads(f.read_text(encoding="utf-8")).get("products", []):
            c = p.get("category") if isinstance(p, dict) else None
            if isinstance(c, str) and _CATEGORY_ID.fullmatch(c):
                found.add(c)
    return tuple(sorted(found))


def category_options(data_dir: Path | None = None) -> list[dict[str, str]]:
    """[{id, label_ka, label_en}] for GET /api/categories, in catalog_categories() order."""
    out = []
    for c in catalog_categories(data_dir):
        ka, en = CATEGORY_LABELS.get(c, (c, c))
        out.append({"id": c, "label_ka": ka, "label_en": en})
    return out
