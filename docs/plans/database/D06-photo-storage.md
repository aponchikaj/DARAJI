# D06 Delivery photos in Cloudinary (optional)

**Status:** done locally (code, unit tests, config). The live check needs the team's Cloudinary keys in
`backend/.env.local`; until then the demo runs with the default `PHOTO_STORE=local`.

**Decision:** photos go to **Cloudinary**, not Supabase Storage (the user's call on 5 Dec). There is no Supabase
Storage bucket and no bucket migration. `SUPABASE_STORAGE_BUCKET` is still in `config.py` and `.env.example` but
nothing reads it.

**Goal:** with `PHOTO_STORE=cloudinary`, delivery photos are private Cloudinary assets instead of files on the
backend's disk; with the default `PHOTO_STORE=local` nothing changes (finding F9).

## What was built

| File | What |
| --- | --- |
| `backend/src/daraji_backend/orchestrator/photos.py` | `PhotoStore` protocol (`save`, `read`), `LocalPhotoStore`, `CloudinaryPhotoStore`, `make_photo_store(settings)` |
| `backend/src/daraji_backend/orchestrator/service.py` | `upload_photos()` calls `self.photo_store.save(order_id, digest, ext, data)`; the store can be injected in the constructor |
| `backend/src/daraji_backend/config.py` | `PHOTO_STORE`, `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `CLOUDINARY_FOLDER` |
| `backend/.env.example` | the same keys, empty, `PHOTO_STORE=local` |
| `backend/pyproject.toml` | dependency `cloudinary>=1.47.0` |
| `backend/scripts/check_cloudinary.py` | live check against the real account |
| `backend/tests/test_photo_store.py` | unit tests, no network |

How the Cloudinary store works:

- Upload with `type=authenticated`, `resource_type=image`, `overwrite=True`, public_id
  `<CLOUDINARY_FOLDER>/<order_id>/<sha256>`. Authenticated assets have no public URL.
- `photos.path` stores `cloudinary:<public_id>.<format>`; local files keep their file path
  (`<PHOTO_DIR>/<order_id>-<sha256[:12]>.<ext>`). The sha256 column and the duplicate-photo check are unchanged.
- Reading builds a signed URL (`sign_url=True`, `secure=True`) with the API secret and fetches it with `httpx`
  (15 s timeout). The secret never leaves the backend; the browser gets no Cloudinary credentials.
- `PHOTO_STORE=cloudinary` with a missing cloud name, key or secret fails at startup with a clear message naming
  the missing settings.

## Config

| Setting | Default | Notes |
| --- | --- | --- |
| `PHOTO_STORE` | `local` | `local` or `cloudinary` |
| `PHOTO_DIR` | `backend/data/photos` | used by `local` |
| `CLOUDINARY_CLOUD_NAME` | empty | |
| `CLOUDINARY_API_KEY` | empty | |
| `CLOUDINARY_API_SECRET` | empty | backend only, never in the frontend or the README |
| `CLOUDINARY_FOLDER` | `daraji/deliveries` | leading/trailing slashes are stripped |

## Tests (`backend/tests/test_photo_store.py`)

- `test_local_store_roundtrip`: save and read back a file on disk.
- `test_cloudinary_upload_is_private_and_named_by_hash`: upload options are `type=authenticated`, image, public_id by
  order and hash; the returned path is `cloudinary:daraji/deliveries/ORD-1/<sha>.jpg`.
- `test_cloudinary_read_uses_signed_authenticated_url`: the read URL is `.../image/authenticated/s--...` and does not
  contain the secret.
- `test_cloudinary_needs_credentials`: missing keys raise `RuntimeError`.
- `test_default_is_local`: no settings means `LocalPhotoStore`.

Run: `cd backend && uv run pytest tests/test_photo_store.py -v`.

## Live check (needs the Cloudinary keys)

```bash
cd backend
uv run python -m scripts.check_cloudinary
```

It uploads a 1x1 PNG as a private asset, reads it back through a signed URL, confirms the plain public URL is
refused (401 or 404), deletes the asset and prints no secrets. Expected output: `signed GET OK`,
`public URL 401 (private, good)` (or 404), `cleaned up`, exit code 0.

## Remaining steps

- [ ] Put `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` in `backend/.env.local` (never commit it).
- [ ] Run the live check above.
- [ ] Optional: `PHOTO_STORE=cloudinary`, run the T1 flow in the UI, check the asset appears under
      `daraji/deliveries/ORD-xxxx/` in the Cloudinary Media Library as authenticated. Decide which store the demo uses.
- [ ] ClickUp D06 -> `done` with the live check output.
