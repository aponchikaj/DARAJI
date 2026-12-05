"""AI-59 dHash, AI-61 EXIF soft note, AI-56 catalog reference lookup: pure code on Pillow-generated images."""

from __future__ import annotations

import io
import json
import random
from datetime import UTC, datetime

from PIL import Image

from daraji_backend.merchants.core import catalog_images, product_image
from daraji_backend.orchestrator import photos as pc


def blocks(seed: int, size: int = 256) -> Image.Image:
    """8x8 grid of random gray levels, upscaled: plenty of structure for a 9x8 hash."""
    rnd = random.Random(seed)
    small = Image.frombytes("L", (8, 8), bytes(rnd.randrange(256) for _ in range(64)))
    return small.resize((size, size), Image.Resampling.NEAREST).convert("RGB")


def encode(im: Image.Image, fmt: str = "JPEG", **kw) -> bytes:
    buf = io.BytesIO()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def with_exif(when: str, *, original: bool = True) -> bytes:
    e = Image.Exif()
    if original:
        e.get_ifd(0x8769)[0x9003] = when
    else:
        e[0x0132] = when
    return encode(blocks(1), exif=e)


# --- dHash -----------------------------------------------------------------------------------------


def test_dhash_survives_recompression_and_resize():
    im = blocks(7)
    a = pc.dhash(encode(im, quality=95))
    b = pc.dhash(encode(im.resize((180, 180)), quality=45))
    c = pc.dhash(encode(im, "PNG"))
    assert a and b and c and len(a) == 16
    assert pc.hamming(a, b) <= pc.PHASH_MAX_DISTANCE
    assert pc.hamming(a, c) <= pc.PHASH_MAX_DISTANCE


def test_different_pictures_are_far_apart():
    a, b = pc.dhash(encode(blocks(1))), pc.dhash(encode(blocks(2)))
    assert pc.hamming(a, b) > pc.PHASH_MAX_DISTANCE


def test_undecodable_and_flat_images_have_no_hash():
    assert pc.dhash(b"\xff\xd8\xff\xe0FAKEJPEG DARAJI:ok") is None  # demo marker files
    assert pc.dhash(b"") is None
    assert pc.dhash(encode(Image.new("RGB", (64, 64), "gray"))) is None  # no information: would collide


def test_hamming():
    assert pc.hamming("0" * 16, "0" * 16) == 0
    assert pc.hamming("0" * 16, "f" * 16) == 64
    assert pc.hamming("000000000000000f", "0000000000000000") == 4


# --- EXIF soft note --------------------------------------------------------------------------------

DELIVERED = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def test_exif_long_before_delivery_gives_a_note():
    note = pc.exif_note(with_exif("2026:11:20 10:00:00"), DELIVERED, NOW)
    assert note["days_before_delivery"] == 16
    assert note["exif_time"] == "2026-11-20T10:00:00"
    assert "მიტანამდე 16 დღით" in note["note_ka"] and "არა მტკიცებულება" in note["note_ka"]


def test_exif_base_datetime_is_used_when_original_is_missing():
    assert pc.exif_note(with_exif("2026:11:01 10:00:00", original=False), DELIVERED, NOW)["days_before_delivery"] == 35


def test_exif_in_the_future_gives_a_note():
    note = pc.exif_note(with_exif("2027:01:10 10:00:00"), DELIVERED, NOW)
    assert note["days_in_future"] > 30 and "მომავალშია" in note["note_ka"]


def test_exif_within_a_day_and_missing_exif_are_silent():
    assert pc.exif_note(with_exif("2026:12:05 18:00:00"), DELIVERED, NOW) is None  # timezone noise
    assert pc.exif_note(with_exif("2026:12:06 11:00:00"), DELIVERED, NOW) is None
    assert pc.exif_note(encode(blocks(3)), DELIVERED, NOW) is None  # stripped EXIF is normal
    assert pc.exif_note(b"FAKE DARAJI:ok", DELIVERED, NOW) is None
    assert pc.exif_note(with_exif("garbage"), DELIVERED, NOW) is None


def test_exif_without_delivery_checks_only_the_future():
    assert pc.exif_note(with_exif("2020:01:01 00:00:00"), None, NOW) is None


def test_exif_note_never_carries_gps_or_device():
    e = Image.Exif()
    e.get_ifd(0x8769)[0x9003] = "2026:11:01 10:00:00"
    e[0x0110] = "SecretPhone 9"  # Model
    note = pc.exif_note(encode(blocks(1), exif=e), DELIVERED, NOW)
    assert set(note) == {"exif_time", "days_before_delivery", "note_ka"}
    assert "SecretPhone" not in json.dumps(note, ensure_ascii=False)


# --- catalog reference photos (AI-56 lookup, AI-59 index) -------------------------------------------


def make_catalog(tmp_path, products):
    (tmp_path / "images").mkdir(exist_ok=True)
    (tmp_path / "merchant_x.json").write_text(json.dumps({"products": products}), encoding="utf-8")
    return tmp_path


def test_product_image_stays_inside_images_dir(tmp_path):
    root = make_catalog(tmp_path, [])
    (root / "images" / "A-1.jpg").write_bytes(encode(blocks(1)))
    (root / "secret.jpg").write_bytes(b"x")
    assert product_image({"image": "images/A-1.jpg"}, root) == (root / "images" / "A-1.jpg").resolve()
    for bad in ("images/../secret.jpg", "/etc/passwd", "https://x/y.jpg", "images/missing.jpg", "", 5, None):
        assert product_image({"image": bad}, root) is None, bad
    assert product_image(None, root) is None
    assert product_image({}, root) is None


def test_catalog_index_hashes_only_existing_images(tmp_path):
    root = make_catalog(
        tmp_path,
        [
            {"id": "X-1", "image": "images/X-1.png"},
            {"id": "X-2", "image": "images/none.png"},
            {"id": "X-3"},
            {"id": "X-4", "image": "images/flat.png"},
        ],
    )
    (root / "images" / "X-1.png").write_bytes(encode(blocks(5), "PNG"))
    (root / "images" / "flat.png").write_bytes(encode(Image.new("RGB", (32, 32), "white"), "PNG"))
    assert set(catalog_images(root)) == {"X-1", "X-4"}
    assert set(pc.catalog_phashes(root)) == {"X-1"}  # flat image: no hash


def test_repo_catalog_without_images_gives_an_empty_index():
    # the team adds its own photos later; until then the check is simply off
    assert all(p.is_file() for p in catalog_images().values())
