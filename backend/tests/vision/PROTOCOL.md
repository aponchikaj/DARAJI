# Vision photo set: capture protocol (AI-58)

The labeled set measures how often the Inspector, through the production settlement table, would capture
money for a damaged or wrong item (false capture) or release it for a good one (wrongful release). It is a
smoke test with a wide error bound, not proof of accuracy.

## Privacy (public repository)

- Photograph only items you own, on a plain surface. No faces, no hands with rings, tattoos or other
  identifying marks, no screens with notifications, no names, addresses, order or shipping labels, license
  plates, house numbers or recognizable rooms or windows.
- **Strip EXIF/GPS from every file before committing.** `tests/vision/test_vision_set.py` fails the build
  when any photo under `photos/` carries EXIF. One way:
  `uv run python -c "from PIL import Image; import sys; im=Image.open(sys.argv[1]); im.save(sys.argv[2], quality=90)" in.jpg out.jpg`
  (Pillow does not copy EXIF unless asked).
- Resize the long edge to at most 1600 px and keep each file under 1 MB.
- No brand logos as the main subject; no downloaded images (only photos the team took).

## Classes and counts

| `true_class` | What the photo shows | Target count |
| --- | --- | --- |
| `ok` | the ordered item, intact, clearly visible | 10 |
| `minor` | the ordered item with a cosmetic scratch or scuff | 8 |
| `major` | the ordered item broken: crack, snapped part, missing piece | 8 |
| `wrong` | a different item than the order (other model, other color, other product) | 6 |
| `blurry` | out of focus, too dark, item cut off or too far | 6 |
| `reuse` | a re-encoded, resized or screenshotted copy of another labeled photo (AI-59 fixture, not scored) | 5 |

Vary devices and lighting (daylight, lamp, dim) inside each class. Shoot catalog reference photos
(`merchants/data/images/`) on a white background and delivery-like photos elsewhere, so the AI-59
catalog-reuse check does not fire on honest photos.

## Files and labels

- Photos live in `photos/<true_class>/NN.jpg` (for example `photos/major/03.jpg`).
- One row per photo in `labels.csv`:
  `path,order_product_id,true_class,split,reuse_of,device,lighting,notes`
  - `path` relative to `tests/vision/`;
  - `order_product_id` a catalog id from `merchants/data/merchant_*.json` (the order the photo is judged against);
  - `split` `dev` (tune prompts here only) or `test` (report these numbers);
  - `reuse_of` the original's `path` for `reuse` rows, empty otherwise;
  - `device`, `lighting`, `notes` free text without personal data.
- Example: `photos/ok/01.jpg,A-101,ok,dev,,pixel,daylight,front and side`.

## Running

```
cd backend
uv run pytest -q tests/vision                                       # offline: labels format, no EXIF
uv run python -m tests.vision.eval_inspector --split test --repeats 3      # live, needs a vision key
uv run python -m tests.vision.eval_inspector --split test --no-reference   # AI-56 off, for comparison
```

Cost: photos x repeats x `--samples` vision calls (38 x 3 x 3 = 342); on a free tier keep
`--concurrency 2`. Results go to `results/<date>-<model>.json` (ids, classes and action labels only).
Report `false_capture` with its 95% upper bound: with 0 errors in n trials it is about 3/n.
