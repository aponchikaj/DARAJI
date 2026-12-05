# AI-56 Inspector: send the catalog reference image with the delivery photo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the vision model a labeled catalog reference image before the delivery photos so wrong-model and wrong-color deliveries are caught from what the item looks like, not only from a text description.

**Architecture:** `orchestrator/app.py:build_service` already passes `catalog_lookup = lambda mid, pid: catalogs[mid][pid]` (the raw product dict from `MerchantCore.catalog`) to `LLMInspector`. `LLMInspector.inspect` (`agent/inspector.py`) builds `extra` text from `model`/`color`, and `_one` calls `llm.json_from_images(system, prompt, images=photos, schema)`. Plan: add an optional `image` field to each product in `merchants/data/merchant_{a,b}.json` (path relative to `merchants/data/`, for example `images/A-101.jpg`); `inspect()` loads it (`_reference(info)`), prepends it to the image list and extends the prompt with a one-line role description. The field is **not** added to `MerchantCore._summary/get_product`, so the Shopper and the merchant MCP never see it (typed-field quarantine unchanged). `json_from_images` takes one flat image list and one prompt, so labels cannot be interleaved as text parts; the order plus the prompt sentence carry the labeling ("image 1 is REFERENCE, images 2..n are DELIVERY"). Provider caps: `GroqLLM.json_from_images` keeps only the first `GROQ_MAX_IMAGES = 3` images (`llm.py:556,773`); the reference is first so it survives, extra delivery photos are dropped on the backup, which AI-13 (`fail_closed`, verdicts from a non-primary model never capture) already neutralizes.

**Tech Stack:** Pillow (for the image prep script; shared dependency with AI-59), pytest.

**Spec:** TASKS.md AI-56 (VIS-02); `04-evals-observability-and-vision.md` section 2 recommendation 1.

## Global Constraints

- The Inspector only describes; `policy/settlement.py` decides money and is untouched (any change there needs Jaba). `contracts.py` untouched (the Verdict schema does not change).
- The reference image is read from local disk inside `merchants/data/images/` only: reject any resolved path outside that directory (no `..`, no absolute paths, no URLs). Missing or unreadable image means text-only inspection, never an exception.
- Buyer complaint text still never reaches the vision prompt (sycophancy risk, research section 2).
- Images are public repo content: only photos the team took or license-compatible files, no brand logos, no people (see Image acquisition). No secrets.
- A merchant-supplied reference is attacker-controlled in a real marketplace (a lying merchant could ship a reference that matches the wrong item). In this demo the catalog is local and trusted; state that in the README real-vs-mock section.

## Interfaces

- Consumes: `catalog_lookup(merchant_id, product_id) -> dict | None` with an optional `image` key; `Order.checkout.items[0].product_id`.
- Produces: `inspector._reference(info: dict, root: Path) -> tuple[bytes, str] | None`; the `json_from_images` call now receives `[reference, *photos]` when a reference exists; `last_meta["reference"]: bool` for the audit entry (`verdict` action already merges `last_meta`).

## Spec problems found

1. The acceptance criterion ("false captures not worse, wrong-model recall equal or better on the VIS photo set") needs the AI-58 labeled set, but the task says `Depends on: none`. Implement and unit-test now; measure after AI-58 with `eval_inspector.py --reference/--no-reference`.
2. The catalog products are fictional (`Sonic S1`, `Pro X`, `X200`), so "the reference image" is a **stand-in** photo of a visually similar real item. Fine for class/color/ports, useless for brand-model distinctions that are not visible. Do not claim more in the README.
3. Reference and delivery photos from the same table/background (which a small team will shoot) can trigger AI-59's `catalog_photo_reuse` (pHash distance <= 5). Shoot references on a plain white background, front-facing, and shoot delivery-like photos in other places and angles.

---

### Task 1: Obtain the reference images (legal, no logos)

**Files:** Create `backend/src/daraji_backend/merchants/data/images/<PRODUCT_ID>.jpg` (up to 10), `backend/src/daraji_backend/merchants/data/images/SOURCES.md` (one table: file, how obtained, photographer, license). Create `backend/scripts/prep_image.py`.

- [ ] **Step 1: Decide the product list.** `merchant_a.json`: A-101, A-102, A-103, A-104, A-201, A-202; `merchant_b.json`: B-104, B-105, B-106, B-201 (verified by reading the JSON). Images are optional per product: where the team has no comparable physical item, leave `image` out; the Inspector falls back to text. Minimum useful set: one wireless earbud (black), one over-ear (silver), one white earbud, one wired headphone, one case, one cable.
- [ ] **Step 2: Source order of preference (all legal):**
  1. **Own photos** of items the team owns or buys cheaply (unbranded or brand covered/cropped). The team owns the copyright and dedicates the file to the project in `SOURCES.md`.
  2. Public-domain/CC0 files from Wikimedia Commons (open the file page and check the license box says CC0 or Public domain; CC BY needs attribution and CC BY-SA is copyleft: avoid for a repo that ships the files).
  3. Do **not** use: stock sites whose licenses forbid redistributing the raw file in a repo (read the license text first), merchant product shots copied from real shops, AI-generated images (unclear rights and unrealistic detail), screenshots.
- [ ] **Step 3: Shooting rules (references):** plain white sheet, daylight, one item, centered, front and slightly above, whole item in frame, no text or logo readable at 100% zoom (cover with matte tape or choose an unbranded item), no hands, faces, screens, or personal objects, no packaging with printed addresses.
- [ ] **Step 4: `scripts/prep_image.py`** (Pillow): open, `ImageOps.exif_transpose`, `thumbnail((1024, 1024))`, convert RGB, `save(out, "JPEG", quality=85)` without passing `exif=` so all EXIF/GPS is dropped. Usage: `cd backend && uv run python -m scripts.prep_image raw.jpg src/daraji_backend/merchants/data/images/A-101.jpg`.
- [ ] **Step 5: Check:** each file <= 200 KB, long edge 1024 px, `Image.open(p).getexif()` is empty (enforced by the test below), eyeball each at 100% zoom for logos and text.

### Task 2: Catalog field and loader (TDD)

**Files:** Modify `backend/src/daraji_backend/merchants/data/merchant_a.json`, `merchant_b.json`, `backend/src/daraji_backend/agent/inspector.py`. Test `backend/tests/test_inspector_reference.py`.

- [ ] **Step 1: Failing test**

```python
from pathlib import Path
import pytest
from daraji_backend.agent.inspector import LLMInspector, _reference
from tests.test_inspector_agreement import OK, _order

class RecordingLLM:
    provider, model = "fake", "vision-1"
    def __init__(self): self.calls = []
    async def json_from_images(self, **kw):
        self.calls.append(kw)
        return dict(OK, findings_ka=[], missing_evidence_ka=[])

def jpeg(tmp_path, name="A-101.jpg"):
    from PIL import Image
    d = tmp_path / "images"; d.mkdir(exist_ok=True)
    Image.new("RGB", (64, 64), "white").save(d / name, "JPEG")
    return d / name

async def test_reference_goes_first_with_a_role_sentence(tmp_path):
    p = jpeg(tmp_path)
    llm = RecordingLLM()
    insp = LLMInspector(llm, lambda m, pid: {"model": "S1", "color": "შავი", "image": "images/A-101.jpg"}, samples=1, data_root=tmp_path)
    await insp.inspect(_order(), [(b"DELIVERY1", "image/jpeg"), (b"DELIVERY2", "image/jpeg")])
    imgs = llm.calls[0]["images"]
    assert imgs[0][0] == p.read_bytes() and [i[0] for i in imgs[1:]] == [b"DELIVERY1", b"DELIVERY2"]
    assert "REFERENCE" in llm.calls[0]["prompt"] and "DELIVERY" in llm.calls[0]["prompt"]
    assert insp.last_meta["reference"] is True

async def test_missing_image_means_text_only(tmp_path):
    llm = RecordingLLM()
    insp = LLMInspector(llm, lambda m, pid: {"model": "S1", "color": "შავი", "image": "images/NOPE.jpg"}, samples=1, data_root=tmp_path)
    await insp.inspect(_order(), [(b"D", "image/jpeg")])
    assert len(llm.calls[0]["images"]) == 1 and "REFERENCE" not in llm.calls[0]["prompt"]
    assert insp.last_meta["reference"] is False

@pytest.mark.parametrize("bad", ["../../.env", "/etc/passwd", "images/../../x.jpg", "http://x/y.jpg"])
def test_path_escape_is_refused(tmp_path, bad):
    assert _reference({"image": bad}, tmp_path) is None

def test_shipped_catalog_images_are_clean():
    import json
    from daraji_backend.merchants.core import DATA_DIR
    from PIL import Image
    for f in ("merchant_a.json", "merchant_b.json"):
        for p in json.loads((DATA_DIR / f).read_text(encoding="utf-8"))["products"]:
            if p.get("image"):
                path = DATA_DIR / p["image"]
                assert path.exists() and path.stat().st_size <= 300_000, p["id"]
                assert len(Image.open(path).getexif()) == 0, f"{p['id']}: EXIF present"
```

- [ ] **Step 2:** `cd backend && uv add pillow` (if AI-59 has not), `uv run pytest tests/test_inspector_reference.py -q` -> FAIL (`_reference` missing, `data_root` kwarg missing).
- [ ] **Step 3: Implement** in `inspector.py`: `REFERENCE_MAX_BYTES = 500_000`; `_reference(info, root)` resolves `(root / info["image"]).resolve()`, requires `resolved.is_relative_to((root / "images").resolve())`, suffix in `.jpg/.jpeg/.png/.webp`, size cap, returns `(bytes, mime)` or `None` on any `OSError`/refusal; `LLMInspector.__init__(..., data_root: Path = DATA_DIR)` (`from daraji_backend.merchants.core import DATA_DIR`). In `inspect()`: `ref = _reference(info, self.data_root)`; `images = [ref, *photos] if ref else photos`; prompt addition when `ref`: `" სურათი 1 არის კატალოგის საცნობარო ფოტო (REFERENCE), დანარჩენი სურათები არის მიტანის ფოტოები (DELIVERY). შეადარე მოდელი, ფერი, პორტები; დაზიანება შეაფასე მხოლოდ DELIVERY ფოტოებზე."`. `_one` takes `images` and `extra` as arguments; `last_meta["reference"] = bool(ref)`. `SYSTEM` is unchanged, so `prompt_sha` does not move (the sentence is per-call); if you also edit `SYSTEM`, the sha changes by design.
- [ ] **Step 4:** Add `"image": "images/<ID>.jpg"` to each product that has a shot in both JSON files; keep JSON formatting identical (indent 1).
- [ ] **Step 5:** `uv run pytest tests/test_inspector_reference.py tests/test_inspector_agreement.py tests/scenarios -q` -> PASS (MockInspector scenarios untouched); `uv run ruff check .`. Commit `git -c commit.gpgsign=false commit -m "Inspector: send the catalog reference image before delivery photos"`.

### Task 3: Measure (after AI-58)

- [ ] **Step 1:** `uv run python tests/vision/eval_inspector.py --no-reference` then `--reference` on the labeled set with the same model and 3 samples; commit both results JSONs.
- [ ] **Step 2:** Accept only if false captures (major/wrong judged `capture_full`) are not worse and wrong-model recall is equal or better; otherwise keep the code behind `INSPECTOR_REFERENCE=false` and report honestly in README (add the setting only in that case).

## Acceptance criteria

- [ ] Tests above green; shipped images have no EXIF, <= 300 KB, listed in `SOURCES.md` with license.
- [ ] Prompt order verified: reference first, then delivery photos, role sentence present only when a reference exists.
- [ ] On the AI-58 set: false captures not worse, wrong-model recall equal or better (numbers committed).

## Risks

- Reference photos of stand-in items can mislead the model into `mismatch` for the real shipped unit; the wrong direction (release) is bounded by `auto_refund_limit`, confidence and 3-sample agreement.
- One extra image per sample multiplies vision tokens by (n+1)/n; Groq backup 3-image cap noted above.
- Repo size: 10 images x 200 KB = 2 MB.

## Owner notes

Photography is the long pole (team members, about 1 hour). Backend change in Nika's folder; images and JSON edits are data, but still coordinate. Lazare owns inspector code.
