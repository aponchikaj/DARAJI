# AI-61 EXIF and provenance soft signals Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the human reviewer a hint when a delivery photo's EXIF capture time does not fit the delivery (for example taken weeks before the item shipped), without ever treating it as proof and without penalizing photos that carry no EXIF.

**Architecture:** `orchestrator/photos.py` today is only the photo store (`LocalPhotoStore`, `CloudinaryPhotoStore`, `make_photo_store`). Add a pure helper there (or a sibling `exif.py` imported from it): `exif_note(data: bytes, delivered_at: datetime | None, now: datetime) -> str | None`, using Pillow `Image.getexif()`. `Daraji.submit_photos` (`orchestrator/service.py`) calls it per uploaded photo next to the existing SHA-256 and AI-59 pHash steps and, when a note exists, writes **one audit entry** `photo_exif_note` (actor `orchestrator`) with `{photo_sha256, note_ka, exif_time}`. It is deliberately **not** added to `order.fraud_signals`: `settlement.decide` sends any fraud signal to `human_review`, which would turn a soft hint into a hard block. The audit entry reaches the human console without a contract change: the review page already renders the bundle's last audit entries (`frontend/src/pages/review-page.tsx`, `b.bundle.audit`) and the audit page filters by order (`/audit?order=`).

**Tech Stack:** Pillow (shared with AI-56/AI-59), pytest.

**Spec:** TASKS.md AI-61 (VIS-05); `04-evals-observability-and-vision.md` section 2 (EXIF as soft signal; C2PA/SynthID not implemented).

## Global Constraints

- Soft signal only: never changes state, never enters `fraud_signals`, never calls an LLM, never moves money. `policy/settlement.py` and `contracts.py` unchanged.
- Missing EXIF is **not** a signal (browsers, messengers and screenshots strip it; the frontend may resize through a canvas): no note, no flag.
- Privacy: the stored photo may contain GPS in EXIF; the note and audit entry carry only the capture time and a delta, never GPS, device model or serial numbers. Do not log EXIF dictionaries.
- Audit entries are permanent and hash-chained: no free text from the image, only a fixed Georgian sentence with numbers.
- C2PA/SynthID/Content Credentials: documented as **not implemented** (no verified programmatic API; absence of a watermark proves nothing). Written in README AI section as a limitation.
- No secrets; no new env required (constant tolerance, below).

## Interfaces

- Consumes: `Order.delivered_at` (set by `sync_delivery`/`demo_deliver`), `self.clock()`, photo bytes.
- Produces: `exif_note(...) -> str | None` returning a Georgian sentence such as `EXIF თარიღი 2026-11-20 მიტანამდე 16 დღით ადრეა (რბილი ნიშანი, არა მტკიცებულება)`; audit action `photo_exif_note`, detail `{"sha256": "...", "exif_time": "2026-11-20T10:00:00", "days_before_delivery": 16, "note_ka": "..."}`.
- Tolerance constants in `photos.py`: `EXIF_EARLIER_THAN_DELIVERY = timedelta(hours=24)` (photo older than the delivery by more than a day), `EXIF_IN_THE_FUTURE = timedelta(hours=24)` (later than now by more than a day). EXIF time has no timezone (local time of the camera), so anything under 24 h is noise.

## Spec problems found

1. EXIF `DateTimeOriginal` lives in the Exif sub-IFD (`0x8769`, tag `0x9003`), `DateTime` in the base IFD (`0x0132`). With Pillow >= 9 `Image.getexif()` returns the base IFD and `exif.get_ifd(0x8769)` the sub-IFD; verify on a real phone JPEG with `uv run python -c "from PIL import Image; e=Image.open('x.jpg').getexif(); print(dict(e), e.get_ifd(0x8769))"` before relying on it. AI-58 strips EXIF from committed photos, so tests must synthesize EXIF.
2. In the demo, `delivered_at` is "now" (`demo_deliver`) and uploads come from repo photos (EXIF stripped) or fake bytes: the note will rarely fire on stage. Use a dedicated test photo with an old EXIF date for a deliberate demo moment, not the labeled set.
3. "Note shown in human console": backend can only provide the audit entry (Order contract is frozen). If Lazare wants an inline badge on the review page, that is a frontend follow-up reading the audit entries for the order (no contract change).

---

### Task 1: exif_note (pure, TDD)

**Files:** Modify `backend/src/daraji_backend/orchestrator/photos.py`. Test `backend/tests/test_photo_exif.py`.

- [ ] **Step 1: Failing test**

```python
import io
from datetime import UTC, datetime, timedelta
from PIL import Image
from daraji_backend.orchestrator.photos import exif_note

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
DELIVERED = NOW - timedelta(hours=2)

def jpeg(exif_time: str | None, *, base_tag=0x0132) -> bytes:
    im = Image.new("RGB", (32, 32), "gray")
    ex = Image.Exif()
    if exif_time:
        ex[base_tag] = exif_time
    b = io.BytesIO(); im.save(b, "JPEG", exif=ex.tobytes() if exif_time else None); return b.getvalue()

def test_photo_taken_weeks_before_delivery_gets_a_note():
    note = exif_note(jpeg("2026:11:20 10:00:00"), DELIVERED, NOW)
    assert note and "2026-11-20" in note and "16" in note

def test_photo_taken_near_delivery_has_no_note():
    assert exif_note(jpeg("2026:12:06 09:30:00"), DELIVERED, NOW) is None

def test_missing_exif_is_not_a_signal():
    assert exif_note(jpeg(None), DELIVERED, NOW) is None
    assert exif_note(b"\xff\xd8\xff\xe0FAKEJPEG", DELIVERED, NOW) is None     # undecodable: no note, no error

def test_future_timestamp_gets_a_note():
    assert exif_note(jpeg("2026:12:20 10:00:00"), DELIVERED, NOW)

def test_unparseable_date_is_ignored():
    assert exif_note(jpeg("not a date"), DELIVERED, NOW) is None

def test_not_delivered_yet_compares_with_now_only_for_future():
    assert exif_note(jpeg("2026:11:20 10:00:00"), None, NOW) is None
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/test_photo_exif.py -q` -> FAIL (`ImportError`).
- [ ] **Step 3: Implement**

```python
EXIF_EARLIER_THAN_DELIVERY = timedelta(hours=24)
EXIF_IN_THE_FUTURE = timedelta(hours=24)

def _exif_time(data: bytes) -> datetime | None:
    try:
        with Image.open(io.BytesIO(data)) as im:
            ex = im.getexif()
            raw = ex.get_ifd(0x8769).get(0x9003) or ex.get(0x0132)    # DateTimeOriginal, else DateTime
        return datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S") if raw else None
    except Exception:  # noqa: BLE001 - provenance hints must never break an upload
        return None

def exif_note(data: bytes, delivered_at: datetime | None, now: datetime) -> str | None:
    taken = _exif_time(data)
    if taken is None:
        return None
    taken_utc = taken.replace(tzinfo=now.tzinfo)   # EXIF has no zone: compare as the same wall clock, 24 h tolerance absorbs the offset
    if taken_utc > now + EXIF_IN_THE_FUTURE:
        return f"EXIF თარიღი {taken:%Y-%m-%d} მომავალშია (რბილი ნიშანი, არა მტკიცებულება)"
    if delivered_at and taken_utc < delivered_at - EXIF_EARLIER_THAN_DELIVERY:
        days = (delivered_at - taken_utc).days
        return f"EXIF თარიღი {taken:%Y-%m-%d} მიტანამდე {days} დღით ადრეა (რბილი ნიშანი, არა მტკიცებულება)"
    return None
```

- [ ] **Step 4:** PASS (adjust the day count in the test if the arithmetic yields 15 vs 16: assert on `"2026-11-20"` and a number between 15 and 16 to avoid an off-by-one trap). Commit `git -c commit.gpgsign=false commit -m "Photos: EXIF soft-signal helper"`.

### Task 2: Audit entry in submit_photos

**Files:** Modify `backend/src/daraji_backend/orchestrator/service.py`. Test `backend/tests/scenarios/test_photo_exif_flow.py`.

- [ ] **Step 1: Failing test** (harness; real JPEG with old EXIF plus the mock marker appended):

```python
async def test_old_exif_writes_a_note_but_does_not_block(h):
    order = await h.held(); await h.service.demo_deliver(order.order_id)
    old = (datetime.now() - timedelta(days=30)).strftime("%Y:%m:%d %H:%M:%S")
    data = jpeg(old) + b"DARAJI:ok"
    res = await h.service.submit_photos(order.order_id, [(data, "image/jpeg")])
    assert res["order"].state.value == "CAPTURED" and res["order"].fraud_signals == []      # soft: no block
    notes = [e for e in h.service.audit.entries(order.order_id) if e["action"] == "photo_exif_note"]
    assert len(notes) == 1 and notes[0]["actor"] == "orchestrator"
    assert set(notes[0]["detail"]) == {"sha256", "exif_time", "days_before_delivery", "note_ka"}
    ok, broken = h.service.audit.verify_chain(full=True)
    assert ok

async def test_no_exif_no_entry(h):
    order = await h.held(); await h.service.demo_deliver(order.order_id)
    await h.service.submit_photos(order.order_id, [(b"JPEG DARAJI:ok", "image/jpeg")])
    assert not [e for e in h.service.audit.entries(order.order_id) if e["action"] == "photo_exif_note"]
```

(import `jpeg` from `tests.test_photo_exif` and `datetime, timedelta` from `datetime`; the date is computed from the real clock because `demo_deliver` stamps `delivered_at` with it.)

- [ ] **Step 2:** Run -> FAIL (no entry written).
- [ ] **Step 3:** Implement in the `submit_photos` loop: compute `note = exif_note(data, order.delivered_at, self.clock())` per photo; collect `(digest, note)`; inside the existing `with self.db.transaction():` block, after the `photos_uploaded` audit append, `for digest, note, taken in notes: self.audit.append(order_id, "orchestrator", "photo_exif_note", {...})`. `exif_time` is the ISO string of the parsed time, so return a small dataclass or tuple from the helper (`exif_info(data, delivered_at, now) -> (note, taken, days) | None`, with `exif_note` as a thin wrapper kept for the tests). Never add to `signals`.
- [ ] **Step 4:** `uv run ruff check . && uv run pytest -q` -> PASS. Commit `git -c commit.gpgsign=false commit -m "Photos: audit note when EXIF time does not fit the delivery"`.

### Task 3: Human console and README

- [ ] **Step 1:** Verify the note is visible: run backend + frontend, upload an old-EXIF test JPEG (generate with the Task 1 helper into `backend/demo_assets/` only if the team wants a demo moment; no personal data), open `/audit?order=ORD-xxxx` and the review page: the `photo_exif_note` row shows with its Georgian sentence. If `frontend/src/features/audit/audit-row.tsx` renders unknown actions generically, nothing else is needed; otherwise ask Lazare for a one-line label.
- [ ] **Step 2:** README AI section (real vs mocked): add "EXIF capture time is a soft hint shown to the human reviewer; missing EXIF is normal. C2PA / SynthID provenance checks are not implemented."

## Acceptance criteria

- [ ] An old EXIF date produces exactly one `photo_exif_note` audit entry and no state change; chain still verifies.
- [ ] Missing/undecodable EXIF produces nothing; tests green; ruff clean.
- [ ] Note visible in the human console (audit view for the order); README states C2PA/SynthID not implemented.

## Risks

- Camera clock wrong or time zone drift: 24 h tolerance, wording says "soft sign, not proof".
- Real uploads often arrive without EXIF (frontend re-encoding, messengers): the feature is silent then; do not market it as a fraud detector.
- Stored originals keep GPS: private store only (local disk or Cloudinary `authenticated`); never include EXIF in API responses or the evidence bundle.

## Owner notes

P2. Backend change in Nika's folder (`photos.py`, `service.py`); frontend display follow-up is Lazare's own folder. No Jaba review needed (no settlement change).
