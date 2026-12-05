# D06 Delivery photos in Supabase Storage (optional) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** With `PHOTO_STORE=supabase`, delivery photos go to a private Supabase Storage bucket instead of the backend's disk; with the default `PHOTO_STORE=local` nothing changes.

**Architecture:** Optional, lowest priority, cut first if late (photos on disk already work for a one-laptop demo, finding F9). A small `PhotoStore` interface with two implementations: `LocalPhotoStore` (today's behavior, moved out of `service.upload_photos`) and `SupabasePhotoStore` (Storage REST API over `httpx`, which the backend already depends on; no new package). The bucket is created by a migration (`insert into storage.buckets`). The `photos.path` column stores either a file path or `storage://<bucket>/<key>`. The browser never gets the service key: if the UI needs to show a photo, the backend returns a short-lived signed URL.

**Tech Stack:** Supabase Storage REST (`/storage/v1/object/...`), httpx, pytest.

**Spec:** `docs/plans/database/README.md` (F9); ClickUp D06; `CLAUDE.md` "inspection photos in Supabase Storage", "Service role key stays in the backend".

## Global Constraints

- Default stays `local`; switching is one env var.
- Private bucket, image MIME types only, 10 MB limit.
- Requires D03 (migrations). Touches Nika's `service.py`: send the diff.
- Before coding Task 3, confirm the REST calls with curl (Task 2): Supabase changed API key formats in 2025 (`sb_secret_...` keys next to the legacy `service_role` JWT). Use the legacy `service_role` JWT for `SUPABASE_SERVICE_ROLE_KEY` in both `apikey` and `Authorization: Bearer` headers unless the curl check shows the new key works.

---

### Task 1: Bucket migration

**Files:**
- Create: `supabase/migrations/<timestamp>_photo_bucket.sql` via `supabase migration new photo_bucket`

- [ ] **Step 1: Paste**

```sql
-- D06: private bucket for delivery photos. Only the backend (service role) reads and writes it.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('inspection-photos', 'inspection-photos', false, 10485760, array['image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do update
set public = excluded.public,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;
```

- [ ] **Step 2:** `supabase db reset`, then Studio (http://127.0.0.1:54323) -> Storage: bucket `inspection-photos`, private.
- [ ] **Step 3:** Commit `git add supabase/migrations/ && git -c commit.gpgsign=false commit -m "DB: private inspection-photos bucket"`

### Task 2: Prove the REST calls with curl (local)

- [ ] **Step 1:** `supabase status -o env | grep -E "SERVICE_ROLE_KEY|API_URL"` (local keys are public demo keys).
- [ ] **Step 2:**

```bash
KEY=<SERVICE_ROLE_KEY>; API=http://127.0.0.1:54321
printf 'hello' > /tmp/p.jpg
curl -s -X POST "$API/storage/v1/object/inspection-photos/test/p.jpg" -H "apikey: $KEY" -H "Authorization: Bearer $KEY" -H "Content-Type: image/jpeg" -H "x-upsert: true" --data-binary @/tmp/p.jpg
curl -s "$API/storage/v1/object/inspection-photos/test/p.jpg" -H "apikey: $KEY" -H "Authorization: Bearer $KEY"
curl -s -X POST "$API/storage/v1/object/sign/inspection-photos/test/p.jpg" -H "apikey: $KEY" -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" -d '{"expiresIn": 120}'
```

Expected: upload returns JSON with `Key`; download prints `hello`; sign returns `{"signedURL": "/object/sign/inspection-photos/test/p.jpg?token=..."}`. If any call differs, adjust Task 3 to what you saw before writing code.

### Task 3: `PhotoStore`

**Files:**
- Create: `backend/src/daraji_backend/orchestrator/photos.py`
- Modify: `backend/src/daraji_backend/config.py` (add `PHOTO_STORE: Literal["local", "supabase"] = "local"`)
- Modify: `backend/.env.example` (add `PHOTO_STORE=local` under the Supabase block with a one-line comment)
- Test: `backend/tests/test_photo_store.py`

**Interfaces:**
- Produces: `PhotoStore` protocol with `save(order_id: str, digest: str, ext: str, data: bytes) -> str` (returns the value for `photos.path`) and `read(path: str) -> bytes`; `LocalPhotoStore(photo_dir: str)`; `SupabasePhotoStore(api_url: str, service_key: str, bucket: str, client: httpx.Client | None = None)`; `make_photo_store(s: Settings) -> PhotoStore`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_photo_store.py
from __future__ import annotations

import httpx

from daraji_backend.orchestrator.photos import LocalPhotoStore, SupabasePhotoStore


def test_local_store_roundtrip(tmp_path):
    store = LocalPhotoStore(str(tmp_path / "photos"))
    path = store.save("ORD-1", "ab" * 32, "jpg", b"img")
    assert path.endswith("ORD-1-abababababab.jpg")
    assert store.read(path) == b"img"


def test_supabase_store_uses_bucket_and_service_key():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"Key": "inspection-photos/orders/ORD-1/x.jpg"})
        return httpx.Response(200, content=b"img")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    store = SupabasePhotoStore("http://sb", "service-key", "inspection-photos", client=client)
    path = store.save("ORD-1", "ab" * 32, "jpg", b"img")
    assert path == f"storage://inspection-photos/orders/ORD-1/{'ab' * 32}.jpg"
    assert store.read(path) == b"img"
    up = seen[0]
    assert up.url.path == f"/storage/v1/object/inspection-photos/orders/ORD-1/{'ab' * 32}.jpg"
    assert up.headers["authorization"] == "Bearer service-key" and up.headers["x-upsert"] == "true"
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_photo_store.py -v` -> FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement**

```python
# backend/src/daraji_backend/orchestrator/photos.py
"""Where delivery photos live: backend disk (default) or a private Supabase Storage bucket."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import httpx

from daraji_backend.config import Settings

MEDIA = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


class PhotoStore(Protocol):
    def save(self, order_id: str, digest: str, ext: str, data: bytes) -> str: ...
    def read(self, path: str) -> bytes: ...


class LocalPhotoStore:
    def __init__(self, photo_dir: str):
        self.dir = Path(photo_dir)

    def save(self, order_id: str, digest: str, ext: str, data: bytes) -> str:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{order_id}-{digest[:12]}.{ext}"
        path.write_bytes(data)
        return str(path)

    def read(self, path: str) -> bytes:
        return Path(path).read_bytes()


class SupabasePhotoStore:
    def __init__(self, api_url: str, service_key: str, bucket: str, client: httpx.Client | None = None):
        self.base = f"{api_url.rstrip('/')}/storage/v1/object"
        self.bucket = bucket
        self.headers = {"apikey": service_key, "Authorization": f"Bearer {service_key}"}
        self.client = client or httpx.Client(timeout=15)

    def save(self, order_id: str, digest: str, ext: str, data: bytes) -> str:
        key = f"orders/{order_id}/{digest}.{ext}"
        r = self.client.post(
            f"{self.base}/{self.bucket}/{key}",
            content=data,
            headers={**self.headers, "Content-Type": MEDIA.get(ext, "image/jpeg"), "x-upsert": "true"},
        )
        r.raise_for_status()
        return f"storage://{self.bucket}/{key}"

    def read(self, path: str) -> bytes:
        bucket, key = path.removeprefix("storage://").split("/", 1)
        r = self.client.get(f"{self.base}/{bucket}/{key}", headers=self.headers)
        r.raise_for_status()
        return r.content


def make_photo_store(s: Settings) -> PhotoStore:
    if s.PHOTO_STORE == "supabase":
        if not s.SUPABASE_SERVICE_ROLE_KEY:
            raise RuntimeError("PHOTO_STORE=supabase needs SUPABASE_SERVICE_ROLE_KEY in backend/.env.local")
        return SupabasePhotoStore(s.SUPABASE_URL, s.SUPABASE_SERVICE_ROLE_KEY, s.SUPABASE_STORAGE_BUCKET)
    return LocalPhotoStore(s.PHOTO_DIR)
```

- [ ] **Step 4: Run** the tests -> PASS.

### Task 4: Use it in the service

**Files:**
- Modify: `backend/src/daraji_backend/orchestrator/service.py` `upload_photos()` (lines ~327-336) and wherever the inspector reads photo bytes (`rg -n "read_bytes\(" backend/src`)
- Modify: `backend/src/daraji_backend/orchestrator/app.py` `build_service` (create the store once: `photo_store=make_photo_store(s)`)

- [ ] **Step 1:** In `upload_photos()`, replace the `mkdir`, `path = ...`, `path.write_bytes(data)` lines with:

```python
                path = self.photo_store.save(order_id, digest, ext, data)
                self.db.add_photo(order_id, digest, path, self.clock().isoformat())
```

and every `Path(p).read_bytes()` on a stored photo with `self.photo_store.read(p)`.

- [ ] **Step 2:** Run `cd backend && uv run pytest -q` (default `local`) -> all green.
- [ ] **Step 3:** Manual: `PHOTO_STORE=supabase` + local service key in `.env.local`, run the T1 flow in the UI or `./smoke.sh`, check Studio -> Storage shows `orders/ORD-xxxx/<sha>.jpg`. Switch back to `local`.
- [ ] **Step 4: Commit**

```bash
git add backend/src/daraji_backend/orchestrator/photos.py backend/src/daraji_backend/orchestrator/service.py backend/src/daraji_backend/orchestrator/app.py backend/src/daraji_backend/config.py backend/.env.example backend/tests/test_photo_store.py
git -c commit.gpgsign=false commit -m "Photos: optional Supabase Storage backend (PHOTO_STORE=supabase)"
```

- [ ] **Step 5:** ClickUp D06 -> `review`, tag Nika. If skipped: set D06 to `done` with the note "kept on disk by decision, see docs/plans/database/README.md F9".

## Self-review

- Duplicate-photo detection (T9) is unchanged: it queries `photos.sha256`, not the files.
- No public bucket, no key in the browser. Signed URLs only if the UI needs to show photos (the evidence bundle currently lists paths, not images).
