# AI-59 Perceptual hash for reused or edited photos Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Catch a delivery photo that is a re-encoded, resized or lightly edited copy of an earlier photo (other order) or of a catalog product image, which SHA-256 misses, and send the order to HUMAN_REVIEW through the existing fraud-signal path.

**Architecture:** Today `orchestrator/service.py:Daraji.submit_photos` computes `hashlib.sha256(data)`, asks `DB.photo_orders(digest)` for other orders with the same digest and appends `duplicate_photo:<order>` to `signals`; `settlement.decide(..., fraud_signals=order.fraud_signals)` turns any signal into `human_review` (`policy/settlement.py` first branch). Plan: a new module `orchestrator/phash.py` computes a 64-bit perceptual hash (`imagehash.phash`, hex string) and Hamming distance; `submit_photos` computes it per photo before storing, compares with `DB.other_phashes(order_id)` and with a catalog index (`Daraji.catalog_phashes: dict[product_id -> hex]`, built at startup from the AI-56 reference images), and appends `phash_duplicate:<order>` or `catalog_photo_reuse:<product_id>`. The hash is stored in a new nullable column `photos.phash` (migration step 80). No change to `settlement.py` (signals already route to a human) and none to `contracts.py` (`Order.fraud_signals` is `list[str]`). Hashing never blocks an upload: undecodable bytes (the fake JPEGs used by the mock demo and most existing tests) yield `None` and no signal.

**Tech Stack:** `imagehash` + Pillow (verify: `cd backend && uv add imagehash pillow`; imagehash pulls numpy, scipy and PyWavelets, check install size and the py311 wheels resolve; if too heavy use `imagehash.dhash` implemented with Pillow only: resize to 9x8 grayscale, compare neighbours, same 64-bit hex format), Supabase migration, pytest.

**Spec:** TASKS.md AI-59 (VIS-04, SEC-08 pHash part); `03-agent-security-and-agentic-payments.md` IMG-02; `04-evals-observability-and-vision.md` section 2 recommendation 3.

## Global Constraints

- Schema only via `supabase/migrations/<ts>_photos_phash.sql` adding step **80** (steps 10-60 exist; AI-49 uses 70); `on conflict (step_no) do nothing` silently skips a clash, so check the other branches. `%1$I` is the schema placeholder, a literal percent is `%%`. RLS is already on for `photos` (step 40); a new column inherits it.
- The LLM never decides this; pure code. Signals can only tighten (send to a human), never loosen.
- Same-order exclusion mirrors the SHA check (`others = [o for o in ... if o != order_id]`): a buyer adding a second angle to the same complaint is not fraud.
- Decoding untrusted images: cap `Image.MAX_IMAGE_PIXELS = 50_000_000`, upload is already capped at 8 MB and 6 files (`orchestrator/app.py`), catch every decode exception and return `None`.
- No secrets; no new env without `.env.example` entry (`PHASH_MAX_DISTANCE=5`).

## Interfaces

- Produces: `phash.phash_of(data: bytes) -> str | None`, `phash.hamming(a: str, b: str) -> int`, `DB.add_photo(order_id, sha256, path, created_at, phash=None)`, `DB.other_phashes(order_id) -> list[tuple[str, str]]` (order id, hash), `Daraji.catalog_phashes`, `phash.catalog_index(catalogs, data_dir) -> dict[str, str]`; fraud signals `phash_duplicate:<ORD-id>` and `catalog_photo_reuse:<product_id>`; setting `PHASH_MAX_DISTANCE: int = Field(5, ge=0, le=16)`.
- Consumes: AI-56 `image` field per product (optional; absent means no catalog comparison); AI-58 reuse variants for calibration.

## Spec problems found

1. "Hamming <= 5 vs catalog images" depends on AI-56's images, not declared in `Depends on`. Implement the catalog branch behind "index may be empty".
2. pHash has false positives on low-information images (blurry/flat photos collapse to similar hashes) and on the team's own references versus demo delivery photos taken on the same table. Mitigations: skip flat images (grayscale range < 16), shoot references on white (AI-56), and calibrate the threshold on the AI-58 set before trusting 5.
3. pHash does not survive large crops or rotation (research); the acceptance "recompressed JPEG variant of T9" is the realistic bar, screenshots and crops of 10% are best-effort. Document it.
4. All existing tests upload fake bytes; real-image tests need Pillow-generated images (below).

---

### Task 1: phash module (pure, TDD)

**Files:** Create `backend/src/daraji_backend/orchestrator/phash.py`, `backend/tests/test_phash.py`. Modify `backend/pyproject.toml`.

- [ ] **Step 1: Failing test**

```python
import io, random
from PIL import Image, ImageDraw
from daraji_backend.orchestrator.phash import hamming, phash_of

def synth(seed: int) -> Image.Image:
    rnd = random.Random(seed)
    im = Image.new("RGB", (256, 256), (240, 240, 240))
    d = ImageDraw.Draw(im)
    for _ in range(12):
        x, y = rnd.randrange(0, 200), rnd.randrange(0, 200)
        d.rectangle([x, y, x + rnd.randrange(20, 90), y + rnd.randrange(20, 90)], fill=tuple(rnd.randrange(0, 200) for _ in range(3)))
    return im

def jpeg(im, q=90, size=None):
    if size: im = im.resize(size)
    b = io.BytesIO(); im.save(b, "JPEG", quality=q); return b.getvalue()

def test_recompressed_and_resized_copy_is_close():
    im = synth(1)
    assert hamming(phash_of(jpeg(im)), phash_of(jpeg(im, q=55, size=(180, 180)))) <= 5

def test_different_images_are_far():
    assert hamming(phash_of(jpeg(synth(1))), phash_of(jpeg(synth(2)))) > 5      # if flaky, change the seeds

def test_undecodable_and_flat_images_have_no_hash():
    assert phash_of(b"\xff\xd8\xff\xe0FAKEJPEG DARAJI:ok") is None
    assert phash_of(jpeg(Image.new("RGB", (64, 64), "white"))) is None
```

- [ ] **Step 2:** `cd backend && uv add imagehash pillow && uv run pytest tests/test_phash.py -q` -> FAIL (module missing).
- [ ] **Step 3: Implement**

```python
"""Perceptual hash for delivery photos: finds recompressed or resized copies that SHA-256 misses."""
from __future__ import annotations
import io
import imagehash
from PIL import Image

Image.MAX_IMAGE_PIXELS = 50_000_000
FLAT_RANGE = 16   # grayscale spread below this carries no usable structure

def phash_of(data: bytes) -> str | None:
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            lo, hi = im.convert("L").getextrema()
            if hi - lo < FLAT_RANGE:
                return None
            return str(imagehash.phash(im.convert("RGB")))
    except Exception:  # noqa: BLE001 - any decode problem means "no hash", never a failed upload
        return None

def hamming(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()

def catalog_index(catalogs: dict[str, dict[str, dict]], data_dir) -> dict[str, str]:
    out = {}
    for catalog in catalogs.values():
        for pid, p in catalog.items():
            if p.get("image") and (h := phash_of((data_dir / p["image"]).read_bytes() if (data_dir / p["image"]).exists() else b"")):
                out[pid] = h
    return out
```

- [ ] **Step 4:** PASS; `uv run ruff check .`; commit `git -c commit.gpgsign=false commit -m "Photos: perceptual hash helpers"`.

### Task 2: Migration and DB

**Files:** Create `supabase/migrations/20261206000200_photos_phash.sql`. Modify `backend/src/daraji_backend/orchestrator/db.py`. Test `backend/tests/test_photos_phash_db.py`.

- [ ] **Step 1: Failing test** (fixture `db` as in `tests/test_db_pg.py`): `add_photo(..., phash="ab" * 8)`; `other_phashes("ORD-2")` returns `[("ORD-1", "abababababababab")]`; `other_phashes("ORD-1")` returns `[]`; inserting `phash="zz"` raises `psycopg.errors.CheckViolation`; rows without a hash are not returned.
- [ ] **Step 2:** Run -> FAIL (`TypeError: add_photo() got an unexpected keyword 'phash'`).
- [ ] **Step 3:** Migration:

```sql
-- AI-59: perceptual hash next to the SHA-256 of each delivery photo (nullable: undecodable files have none).
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(80, 'photos_phash', $ddl$
alter table %1$I.photos add column if not exists phash text
    check (phash is null or phash ~ '^[0-9a-f]{16}$');
create index if not exists photos_phash on %1$I.photos (phash) where phash is not null;
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
```

  `db.py`: `add_photo(..., phash: str | None = None)` inserts the column; `other_phashes(order_id)` = `SELECT order_id, phash FROM photos WHERE phash IS NOT NULL AND order_id <> %s`.
- [ ] **Step 4:** `supabase db reset` (repo root), run the test -> PASS; also `uv run pytest tests/test_schema_install.py tests/test_db_security.py -q`. Commit `git -c commit.gpgsign=false commit -m "DB: photos.phash column (step 80)"`.

### Task 3: Fraud signals in submit_photos

**Files:** Modify `backend/src/daraji_backend/orchestrator/service.py`, `backend/src/daraji_backend/orchestrator/app.py` (`build_service`), `backend/src/daraji_backend/config.py`, `backend/.env.example`. Test `backend/tests/scenarios/test_phash.py`.

- [ ] **Step 1: Failing test** (harness `h`, real JPEG bytes with the mock marker appended after the JPEG data, which Pillow ignores and `MockInspector` reads from the last 256 bytes):

```python
from tests.test_phash import synth, jpeg

def real(im, marker="ok", **kw): return jpeg(im, **kw) + b"DARAJI:" + marker.encode()

async def test_recompressed_copy_on_second_order_goes_to_human(h):
    first = await h.held()
    await h.service.demo_deliver(first.order_id)
    await h.service.submit_photos(first.order_id, [(real(synth(1)), "image/jpeg")])
    second = await h.held("A-103")
    await h.service.demo_deliver(second.order_id)
    copy = real(synth(1), q=55, size=(180, 180))            # new bytes, same picture
    res = await h.service.submit_photos(second.order_id, [(copy, "image/jpeg")])
    assert any(s.startswith("phash_duplicate:") for s in res["order"].fraud_signals)
    assert not any(s.startswith("duplicate_photo:") for s in res["order"].fraud_signals)   # SHA-256 alone missed it
    assert res["order"].state.value == "HUMAN_REVIEW"

async def test_different_photo_is_not_flagged(h):
    first = await h.held(); await h.service.demo_deliver(first.order_id)
    await h.service.submit_photos(first.order_id, [(real(synth(1)), "image/jpeg")])
    second = await h.held("A-103"); await h.service.demo_deliver(second.order_id)
    res = await h.service.submit_photos(second.order_id, [(real(synth(2)), "image/jpeg")])
    assert res["order"].fraud_signals == [] and res["order"].state.value == "CAPTURED"

async def test_same_order_second_angle_is_not_flagged(h):
    o = await h.held(); await h.service.demo_deliver(o.order_id)
    await h.service.submit_photos(o.order_id, [(real(synth(1), marker="blurry"), "image/jpeg")])
    res = await h.service.submit_photos(o.order_id, [(real(synth(1), marker="ok", q=60), "image/jpeg")])
    assert not any(s.startswith("phash_duplicate") for s in res["order"].fraud_signals)

async def test_catalog_image_reuse(h, tmp_path):
    h.service.catalog_phashes = {"A-101": phash_of(jpeg(synth(7)))}
    o = await h.held(); await h.service.demo_deliver(o.order_id)
    res = await h.service.submit_photos(o.order_id, [(real(synth(7), q=60), "image/jpeg")])
    assert "catalog_photo_reuse:A-101" in res["order"].fraud_signals and res["order"].state.value == "HUMAN_REVIEW"
```

(import `phash_of` from `daraji_backend.orchestrator.phash`.)

- [ ] **Step 2:** `cd backend && uv run pytest tests/scenarios/test_phash.py -q` -> FAIL.
- [ ] **Step 3: Implement** in `submit_photos`: inside the per-photo loop compute `ph = phash_of(data)`; keep `stored.append((digest, path, ph))` (update the two consumers: `add_photo(order_id, digest, path, ts, ph)` and the audit `sha256` list comprehension); after the loop compare each non-None `ph` with `self.db.other_phashes(order_id)` and with `self.catalog_phashes` using `hamming(ph, other) <= self.s.PHASH_MAX_DISTANCE`, appending `phash_duplicate:<order>` (first match per order) and `catalog_photo_reuse:<product_id>` to `signals`; add `"phash": [..]` to the `photos_uploaded` audit detail (hashes only). `Daraji.__init__` gains `catalog_phashes: dict[str, str] | None = None` (default `{}`); `build_service` passes `catalog_index({mid: MerchantCore(mid).catalog ...}, DATA_DIR)`. Add `PHASH_MAX_DISTANCE` to `Settings` and `.env.example`.
- [ ] **Step 4:** Whole suite: `uv run ruff check . && uv run pytest -q` -> PASS (T9 and `test_complaints` untouched because fake bytes yield no hash).
- [ ] **Step 5:** Commit `git -c commit.gpgsign=false commit -m "Photos: phash_duplicate and catalog_photo_reuse fraud signals"`.

### Task 4: Calibrate on the labeled set (after AI-58)

- [ ] **Step 1:** Script one-off in `tests/vision/test_phash_calibration.py` (offline, skips without the set): compute hashes of all non-`reuse` photos, assert the minimum pairwise distance is > `PHASH_MAX_DISTANCE`, and that every `reuse` row is within the threshold of its `reuse_of` original (except documented crops/screenshots: mark those rows `notes=known_miss` and assert they are the only misses).
- [ ] **Step 2:** If a legitimate pair is within 5, lower `PHASH_MAX_DISTANCE` (3-4) or tighten `FLAT_RANGE`, record the numbers in `docs/plans/ai/A05-inspector-vision.md`. Commit.

## Acceptance criteria

- [ ] Recompressed/resized JPEG variant of an earlier photo raises `phash_duplicate` and the order lands in HUMAN_REVIEW (test above, also add the variant next to T9 in `tests/scenarios/test_scenarios.py` if the team wants it in the T-list).
- [ ] IMG-02 passes; legitimate distinct photos and same-order second angles are not flagged.
- [ ] Existing scenarios T1-T12 unchanged and green; migration applies on a fresh `supabase db reset`.

## Risks

- Heavy dependency tree (numpy/scipy) slows CI and the demo machine install: measure `uv sync` time; fall back to Pillow-only dHash if needed.
- False positives route a legitimate buyer to a human (safe direction, costs time); false negatives (crops, screenshots) remain: documented.
- Never log image content; the audit stores only hex hashes.

## Owner notes

Touches `service.py`, `db.py`, a migration and `pyproject.toml` in Nika's folder: coordinate. No Jaba review needed for settlement (unchanged), but tell Jaba the new signal names appear in the human console (`fraud_signals`, frontend `FraudSignals` renders any string).
