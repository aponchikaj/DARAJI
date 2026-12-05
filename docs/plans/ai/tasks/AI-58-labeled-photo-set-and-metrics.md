# AI-58 Labeled photo set and Inspector metrics script Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace claims about vision accuracy with numbers: a labeled set of real photos, a script that runs the real `LLMInspector` plus the real settlement table over it, and a committed result that states what n can and cannot prove.

**Architecture:** Data in `backend/tests/vision/photos/<true_class>/NN.jpg` plus `backend/tests/vision/labels.csv`. `backend/tests/vision/metrics.py` holds pure functions (confusion matrix, false-capture rate, wrongful-release rate, minor handling, consistency, the zero-error upper bound) so they are tested offline. `backend/tests/vision/eval_inspector.py` is the live runner: for each labeled photo it builds an `Order` stub (same shape as `_order()` in `tests/test_inspector_agreement.py`, with `product_id` from the CSV), runs `LLMInspector(make_llm(s, model=s.vision_model), catalog_lookup, samples=3).inspect(order, [(bytes, mime)])` R times, maps each verdict to an action with `policy.settlement.decide(verdict, total=..., auto_refund_limit=300, attempt=1, fraud_signals=[], ...)` (the production table, unmodified) and writes `backend/tests/vision/results/<date>-<model>.json`. Reused-photo variants are not scored here; they are fixtures for AI-59.

**Tech Stack:** Pillow (EXIF check and image prep), csv (stdlib), pytest, a vision-capable key (Gemini primary).

**Spec:** TASKS.md AI-58 (VIS-01); `04-evals-observability-and-vision.md` section 2 "Labeled photo set and metrics".

## Global Constraints

- **Privacy (public repo):** no faces, hands with identifying marks, screens with notifications, names, addresses, order labels, license plates, or location. **EXIF/GPS stripped from every committed file**; an offline test fails the build if any photo carries EXIF. Team members photograph only their own items.
- LLM never moves money: the script only reads verdicts; `settlement.py` is called, not changed. Any proposed change to the table from these results goes to Jaba.
- `@pytest.mark.llm` for anything that calls a model; dataset consistency tests are offline and run in default CI.
- Never claim "0% errors": with 0 errors in n trials the 95% upper bound is `1 - 0.05**(1/n)` (about `3/n`); print it.
- Results contain ids, classes, verdict labels, no model prompts or keys.

## Interfaces

- Consumes: `LLMInspector`, `settlement.decide`, `make_llm`, `MerchantCore(...).catalog` for `catalog_lookup`; labels CSV.
- `labels.csv` columns: `path,order_product_id,true_class,split,reuse_of,device,lighting,notes`
  - `path` relative to `backend/tests/vision/`, for example `photos/ok/03.jpg`.
  - `true_class` in `ok | minor | major | wrong | blurry | reuse` (`reuse` rows are AI-59 fixtures).
  - `split` in `dev | test` (tune prompts on `dev` only; report `test`).
  - `reuse_of` is the `path` of the original for `reuse` rows, else empty.
  - Example rows: `photos/ok/01.jpg,A-101,ok,dev,,pixel,daylight,front and side` and `photos/wrong/02.jpg,A-101,wrong,test,,iphone,lamp,different earbuds than ordered`.
- Produces: `results/<date>-<model>.json` with `{model, samples, reference, n, confusion, false_capture: {k, n, upper95}, wrongful_release, minor_as_ok, blurry_asked_more, consistency}`.

## Spec problems found

1. "30+ real photos across ok/minor/major/wrong/blurry plus 5 reused variants" gives per-class counts too small for rates: with 6 wrong-item photos a zero-error result only bounds the false-capture rate near 39%. Recommended mix: ok 10, minor 8, major 8, wrong 6, blurry 6 (38) + 5 reuse. Say plainly in the README that this is a smoke test with a wide bound, not proof.
2. "False capture" needs one definition: `capture_full` when truth is `major` or `wrong` (costly). Also report `minor_as_ok` (`capture_full` on minor, a missed 15% offer) separately.
3. Prompt tuning on the same photos overfits; the `split` column and reporting only `test` rows fixes it.
4. Cost: 38 photos x 3 repeats x 3 samples = 342 vision calls per configuration; on a free tier use `--concurrency 2` and run configurations on different days or keys.

---

### Task 1: Metrics (pure, offline TDD)

**Files:** Create `backend/tests/vision/__init__.py`, `backend/tests/vision/metrics.py`, `backend/tests/vision/test_metrics.py`.

- [ ] **Step 1: Failing test**

```python
import math
from tests.vision.metrics import upper95_zero_errors, score

def test_zero_error_bound_matches_rule_of_three():
    assert math.isclose(upper95_zero_errors(20), 1 - 0.05 ** (1 / 20))   # about 0.139
    assert abs(upper95_zero_errors(30) - 3 / 30) < 0.01

def test_score_counts_false_capture_and_wrongful_release():
    rows = [  # (truth, action kinds over 3 repeats)
        ("major", ["release", "release", "human_review"]),
        ("wrong", ["capture_full", "release", "release"]),
        ("ok", ["capture_full"] * 3),
        ("ok", ["release", "capture_full", "capture_full"]),
        ("blurry", ["ask_more_evidence"] * 3),
        ("minor", ["offer_discount", "offer_discount", "capture_full"]),
    ]
    m = score(rows)
    assert m["false_capture"] == {"k": 1, "n": 6}          # 6 repeats on bad photos
    assert m["wrongful_release"] == {"k": 1, "n": 6}
    assert m["blurry_asked_more"] == {"k": 3, "n": 3}
    assert m["minor_as_ok"] == {"k": 1, "n": 3}
    assert m["consistency"] == 2 / 6                        # photos with one identical action across repeats (first ok, blurry)
```

- [ ] **Step 2:** `cd backend && uv run pytest tests/vision/test_metrics.py -q` -> FAIL.
- [ ] **Step 3:** Implement `score(rows)`: `false_capture` counts over every repeat of photos with truth in {major, wrong}; `wrongful_release` counts `release` over every repeat of `ok`; `blurry_asked_more` counts `ask_more_evidence` over repeats of `blurry`; `minor_as_ok` as above; `consistency` = fraction of photos whose repeats map to one action kind; `confusion` = dict truth -> Counter(action). `upper95_zero_errors(n) = 1 - 0.05 ** (1 / n)`.
- [ ] **Step 4:** PASS; commit `git -c commit.gpgsign=false commit -m "Vision: pure metrics for the labeled photo set"`.

### Task 2: Capture protocol and dataset guard

**Files:** Create `backend/scripts/strip_photo.py` (or reuse AI-56's `prep_image.py`), `backend/tests/vision/test_dataset.py`.

- [ ] **Step 1: Protocol (write it into the PR description and follow it):**
  - **Items:** use the demo product type (wireless earbuds + case). `ok`: the real item, intact, 10 shots varying angle, light (daylight, lamp, dim), background (desk, cloth, floor tiles), and device (at least 2 phones). `minor`: a scratch or scuff made on a cheap case or a sacrificial item (a key-scratch on a case lid), 8 shots. `major`: a cracked case or a visibly broken/missing part on a cheap or already broken item (never damage borrowed property), 8 shots. `wrong`: a different earbud model/color, or a different object class (cable, case) while `order_product_id` says A-101, 6 shots. `blurry`: motion blur, underexposed, item cut off, item hidden by a hand-free cover, 6 shots. `reuse`: take 5 existing `ok`/`major` files and make variants: re-save at quality 60, resize 70%, crop 10%, screenshot of the screen, brightness +20% (script it with Pillow; these never get real EXIF).
  - **Frame:** whole item in frame (except `blurry`), no text readable, no logos prominent (matte tape), no people, no hands if they show identifying marks, no packaging labels with names or addresses, no screen contents.
  - **Files:** shoot at normal phone resolution, then `uv run python -m scripts.strip_photo in/ out/`: `ImageOps.exif_transpose`, `thumbnail((1280, 1280))`, RGB JPEG q85, saved without `exif=` (removes all EXIF including GPS). Name `photos/<class>/NN.jpg`.
  - **Labels:** fill `labels.csv` while shooting (not afterwards); a second team member re-labels 10 random photos blind; disagreements are removed or relabeled.
- [ ] **Step 2: Failing offline test** `test_dataset.py` (skips when `labels.csv` is absent so it can land first):

```python
import csv, pathlib, pytest
from PIL import Image

ROOT = pathlib.Path(__file__).parent
LABELS = ROOT / "labels.csv"
pytestmark = pytest.mark.skipif(not LABELS.exists(), reason="dataset not shot yet")
ROWS = list(csv.DictReader(LABELS.open(encoding="utf-8"))) if LABELS.exists() else []

def test_every_row_has_a_file_and_every_file_a_row():
    files = {p.relative_to(ROOT).as_posix() for p in (ROOT / "photos").rglob("*.jpg")}
    assert files == {r["path"] for r in ROWS}

def test_no_exif_or_gps_in_any_photo():
    for r in ROWS:
        assert len(Image.open(ROOT / r["path"]).getexif()) == 0, r["path"]

def test_class_counts_and_split():
    from collections import Counter
    c = Counter(r["true_class"] for r in ROWS)
    assert c["ok"] >= 10 and c["minor"] >= 8 and c["major"] >= 8 and c["wrong"] >= 6 and c["blurry"] >= 6 and c["reuse"] >= 5
    assert {r["split"] for r in ROWS if r["true_class"] != "reuse"} == {"dev", "test"}

def test_reuse_rows_point_to_an_original():
    paths = {r["path"] for r in ROWS}
    assert all(r["reuse_of"] in paths for r in ROWS if r["true_class"] == "reuse")
```

- [ ] **Step 3:** After shooting: run the test -> fix files until PASS. Size check: `du -sh backend/tests/vision/photos` (expect < 12 MB). Commit photos and CSV: `git -c commit.gpgsign=false commit -m "Vision: labeled delivery photo set (no EXIF, no faces)"`.

### Task 3: The live script

**Files:** Create `backend/tests/vision/eval_inspector.py`, `backend/tests/vision/results/.gitkeep`.

- [ ] **Step 1:** CLI: `uv run python -m tests.vision.eval_inspector --samples 3 --repeats 3 --split test --reference/--no-reference --concurrency 2 --out tests/vision/results`. Flow: load CSV (skip `reuse`), build the LLM with `make_llm(settings_from_env, model=...)` (key from the environment, not committed), the inspector with `LLMInspector(llm, lookup, samples=N, ...)` (AI-56's reference toggle: pass `catalog_lookup` returning the product dict without `image` for `--no-reference`), run `repeats` times per photo under an `asyncio.Semaphore`, map verdicts to `settlement.decide(...)` kinds, call `metrics.score`, print a table (confusion matrix, rates with `k/n` and `upper95`, consistency) and write the JSON.
- [ ] **Step 2:** Error handling: an `InvalidVerdict` or `LLMError` counts as `human_review` for scoring and is tallied as `errors`; never crash the run on one photo.
- [ ] **Step 3:** Offline smoke test with a `QueueLLM` over 2 fake photos (monkeypatched CSV rows) asserting the printed metrics and the JSON keys, so the script cannot rot between live runs.
- [ ] **Step 4:** Live run on Gemini: `LLM_PROVIDER=gemini LLM_API_KEY=... uv run python -m tests.vision.eval_inspector --split test`; commit `results/<date>-<model>.json`. State in `docs/plans/ai/A05-inspector-vision.md` and the README AI section: n, the bound, and that results are one model on one small set.
- [ ] **Step 5:** Ruff and tests: `uv run ruff check . && uv run pytest -q`. Commit `git -c commit.gpgsign=false commit -m "Vision: Inspector metrics script and first Gemini results"`.

## Acceptance criteria

- [ ] Script prints confusion matrix, false-capture rate, wrongful-release rate, consistency and the n-based bound; results JSON committed.
- [ ] Dataset test green: class counts met, no EXIF, every row has a file.
- [ ] No faces or personal data (second person reviews the thumbnails before the commit).

## Risks

- Real photos of intact items in different rooms may look "damaged" to the model (shadows); that is the information we want, do not curate them away.
- Preview or tier model changes shift results; the JSON records the model id and date.
- The 5 reuse variants are the AI-59 calibration data; do not edit them after the AI-59 threshold is set.

## Owner notes

Photography needs 2-3 team members (about 1.5 hours). Lazare writes code and runs the eval; Nika/Jaba review the privacy of the photos before merge. Backend tests directory only; no production code.
