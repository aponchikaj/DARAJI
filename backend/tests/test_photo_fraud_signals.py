"""submit_photos with real (Pillow-generated) images: AI-59 pHash signals, AI-61 EXIF audit note, AI-60/62 merge.

Images carry the MockInspector marker after the image data (PNG ignores trailing bytes), so the verdict is
deterministic while dHash and EXIF read the real picture.
"""

from __future__ import annotations

import io
import json
import random

from PIL import Image

from daraji_backend.contracts import Verdict
from daraji_backend.merchants import core as merchant_core
from daraji_backend.orchestrator import photos as pc


def picture(seed: int, size: int = 256, exif: Image.Exif | None = None, fmt: str = "PNG", **kw) -> bytes:
    rnd = random.Random(seed)
    small = Image.frombytes("L", (8, 8), bytes(rnd.randrange(256) for _ in range(64)))
    im = small.resize((size, size), Image.Resampling.NEAREST).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, fmt, **({"exif": exif} if exif is not None else {}), **kw)
    return buf.getvalue()


async def upload(h, order_id: str, data: bytes, marker: str = "ok", mime: str = "image/png") -> dict:
    data += b" DARAJI:" + marker.encode()
    r = await h.api.post(f"/api/orders/{order_id}/photos", files=[("files", ("p", data, mime))])
    assert r.status_code == 200, r.text
    return r.json()


async def delivered(h, product_id: str = "A-101"):
    order = await h.held(product_id)
    await h.service.demo_deliver(order.order_id)
    return order


def phashes(h, order_id):
    return [r[0] for r in h.service.db.conn.execute("SELECT phash FROM photos WHERE order_id=%s", (order_id,))]


async def test_recompressed_photo_on_another_order_goes_to_a_human(h):
    first = await delivered(h)
    res = await upload(h, first.order_id, picture(11))
    assert res["order"]["state"] == "CAPTURED"
    assert phashes(h, first.order_id)[0] and len(phashes(h, first.order_id)[0]) == 16
    second = await delivered(h, "A-103")
    # same picture, smaller and recompressed as JPEG: different SHA-256, near-identical dHash
    res = await upload(h, second.order_id, picture(11, size=200, fmt="JPEG", quality=50), mime="image/jpeg")
    assert f"phash_duplicate:{first.order_id}" in res["order"]["fraud_signals"]
    assert not any(s.startswith("duplicate_photo:") for s in res["order"]["fraud_signals"])
    assert res["order"]["state"] == "HUMAN_REVIEW"


async def test_exact_copy_reports_the_sha_signal_only(h):
    first = await delivered(h)
    await upload(h, first.order_id, picture(12))
    second = await delivered(h, "A-103")
    res = await upload(h, second.order_id, picture(12))
    sig = res["order"]["fraud_signals"]
    assert f"duplicate_photo:{first.order_id}" in sig and not any(s.startswith("phash_") for s in sig)


async def test_different_photos_and_marker_files_raise_no_phash_signal(h):
    first = await delivered(h)
    await upload(h, first.order_id, picture(21))
    second = await delivered(h, "A-103")
    res = await upload(h, second.order_id, picture(22))
    assert res["order"]["fraud_signals"] == [] and res["order"]["state"] == "CAPTURED"
    third = await delivered(h)
    res = await h.photo(third.order_id, "ok")  # demo marker bytes: not an image
    assert res["order"]["state"] == "CAPTURED" and phashes(h, third.order_id) == [None]


async def test_catalog_photo_reuse(h, tmp_path, monkeypatch):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "A-101.png").write_bytes(picture(31))
    (tmp_path / "merchant_a.json").write_text(
        json.dumps({"products": [{"id": "A-101", "image": "images/A-101.png"}]}), encoding="utf-8"
    )
    monkeypatch.setattr(merchant_core, "DATA_DIR", tmp_path)
    order = await delivered(h)
    res = await upload(h, order.order_id, picture(31, size=300, fmt="JPEG", quality=70), mime="image/jpeg")
    assert "catalog_photo_reuse:A-101" in res["order"]["fraud_signals"]
    assert res["order"]["state"] == "HUMAN_REVIEW"


async def test_exif_note_is_an_audit_entry_not_a_fraud_signal(h):
    order = await delivered(h)
    e = Image.Exif()
    e.get_ifd(0x8769)[0x9003] = "2025:01:01 10:00:00"
    res = await upload(h, order.order_id, picture(41, exif=e, fmt="JPEG"), mime="image/jpeg")
    assert res["order"]["fraud_signals"] == [] and res["order"]["state"] == "CAPTURED"
    notes = [x for x in h.service.audit.entries(order.order_id) if x["action"] == "photo_exif_note"]
    assert len(notes) == 1 and notes[0]["actor"] == "orchestrator"
    detail = notes[0]["detail"]
    detail = json.loads(detail) if isinstance(detail, str) else detail
    assert detail["exif_time"] == "2025-01-01T10:00:00" and detail["days_before_delivery"] > 300
    assert "არა მტკიცებულება" in detail["note_ka"]


class FlaggingInspector:
    """Stand-in for LLMInspector: a fine verdict plus last_meta flags (AI-60 channel)."""

    def __init__(self, flags):
        self.flags, self.limit_of, self.last_meta = flags, None, {}

    async def inspect(self, order, photos):
        self.last_meta = {"flags": self.flags, "limit_seen": self.limit_of(order)}
        return Verdict(product_match="match", damage="none", evidence_quality="clear", confidence=0.95)


async def test_inspector_flags_become_fraud_signals_and_the_limit_is_wired(h):
    order = await delivered(h)
    h.service.inspector = FlaggingInspector(["photo_text_instruction"])
    res = await h.photo(order.order_id, "ok")
    assert res["order"]["fraud_signals"] == ["photo_text_instruction"]
    assert res["order"]["state"] == "HUMAN_REVIEW"
    assert res["action"]["kind"] == "human_review"
    assert h.service.inspector.last_meta["limit_seen"] == 150  # mandate auto_approve_limit for AI-62


async def test_no_flags_keep_the_normal_path(h):
    order = await delivered(h)
    h.service.inspector = FlaggingInspector([])
    res = await h.photo(order.order_id, "ok")
    assert res["order"]["fraud_signals"] == [] and res["order"]["state"] == "CAPTURED"


def test_phash_threshold_constant():
    assert pc.PHASH_MAX_DISTANCE == 5
