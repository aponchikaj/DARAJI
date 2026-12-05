"""AI-58 offline checks: labels.csv format, no EXIF in committed photos, metric functions. No LLM calls."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from daraji_backend.merchants.core import MerchantCore
from tests.vision import eval_inspector as ev

PRODUCT_IDS = {pid for m in ("merchant_a", "merchant_b", "merchant_c") for pid in MerchantCore(m).catalog}


def committed_photos() -> list:
    root = ev.HERE / "photos"
    return sorted(p for p in root.rglob("*") if p.suffix.lower() in ev.PHOTO_SUFFIXES) if root.is_dir() else []


def test_labels_csv_is_valid():
    assert ev.validate_labels(ev.LABELS, PRODUCT_IDS) == []


def test_every_committed_photo_is_labeled():
    labeled = {r["path"] for r in ev.read_labels()}
    assert {p.relative_to(ev.HERE).as_posix() for p in committed_photos()} <= labeled


def test_committed_photos_carry_no_exif():
    with_exif = []
    for photo in committed_photos():  # passes on an empty set: the team adds its own photos
        with Image.open(photo) as im:
            if im.getexif() or "exif" in im.info:
                with_exif.append(photo.relative_to(ev.HERE).as_posix())
    assert with_exif == [], "strip EXIF/GPS before committing (see PROTOCOL.md)"


def test_exif_check_detects_exif(tmp_path):
    e = Image.Exif()
    e[0x0110] = "phone"
    Image.new("RGB", (8, 8)).save(tmp_path / "x.jpg", exif=e)
    with Image.open(tmp_path / "x.jpg") as im:
        assert im.getexif()


def test_validate_labels_catches_bad_rows(tmp_path):
    (tmp_path / "photos" / "ok").mkdir(parents=True)
    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "JPEG")
    (tmp_path / "photos" / "ok" / "01.jpg").write_bytes(buf.getvalue())
    good = "photos/ok/01.jpg,A-101,ok,dev,,pixel,daylight,front"
    csv = tmp_path / "labels.csv"
    csv.write_text(",".join(ev.COLUMNS) + "\n" + good + "\n", encoding="utf-8")
    assert ev.validate_labels(csv, PRODUCT_IDS) == []
    bad_rows = [
        "photos/ok/02.jpg,A-101,ok,dev,,pixel,daylight,",  # file missing
        "photos/ok/01.jpg,Z-999,great,train,,pixel,daylight,",  # duplicate, unknown product/class/split
        "../secret.jpg,A-101,ok,dev,,,,",  # outside photos/
        "photos/reuse/01.jpg,A-101,reuse,dev,,,,",  # reuse without reuse_of
    ]
    csv.write_text(",".join(ev.COLUMNS) + "\n" + good + "\n" + "\n".join(bad_rows) + "\n", encoding="utf-8")
    problems = " | ".join(ev.validate_labels(csv, PRODUCT_IDS))
    for needle in ("file missing", "duplicate", "unknown product", "true_class", "split", "under photos/", "reuse_of"):
        assert needle in problems
    csv.write_text("path,class\n", encoding="utf-8")
    assert "header" in ev.validate_labels(csv)[0]


# --- metrics -------------------------------------------------------------------------------------------


def run(path, true_class, action):
    return {"path": path, "true_class": true_class, "action": action}


def test_zero_errors_bound_is_about_three_over_n():
    assert ev.upper95(0, 100) == pytest.approx(0.0295, abs=1e-3)
    assert ev.upper95(0, 14) == pytest.approx(1 - 0.05 ** (1 / 14))
    assert ev.upper95(0, 0) is None
    assert 0.1 < ev.upper95(1, 10) < 0.5
    assert ev.rate(0, 30)["rule_of_three"] == pytest.approx(0.1)


def test_summary_counts_money_errors():
    runs = [
        run("ok1", "ok", "capture_full"),
        run("ok1", "ok", "capture_full"),
        run("ok2", "ok", "release"),  # wrongful release
        run("mi1", "minor", "capture_full"),  # minor_as_ok
        run("ma1", "major", "release"),
        run("ma1", "major", "capture_full"),  # false capture, and an inconsistent photo
        run("wr1", "wrong", "release"),
        run("bl1", "blurry", "ask_more_evidence"),
    ]
    s = ev.summarize(runs)
    assert s["confusion"]["major"] == {"capture_full": 1, "release": 1}
    assert (s["false_capture"]["k"], s["false_capture"]["n"]) == (1, 3)
    assert (s["wrongful_release"]["k"], s["wrongful_release"]["n"]) == (1, 4)
    assert (s["minor_as_ok"]["k"], s["blurry_asked_more"]["k"]) == (1, 1)
    assert s["consistency"] == {"stable": 5, "photos": 6, "share": 5 / 6}
    assert s["as_expected"]["k"] == 5


def test_empty_set_summarizes_without_errors():
    s = ev.summarize([])
    assert s["n"] == 0 and s["false_capture"]["upper95"] is None and s["consistency"]["share"] is None
