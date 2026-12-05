"""Live Cloudinary check: upload a 1x1 PNG as a private asset, read it back, prove the public URL is refused.

Run: uv run python -m scripts.check_cloudinary   (needs CLOUDINARY_* in backend/.env.local; prints no secrets)
"""

from __future__ import annotations

import base64
import hashlib
import sys

import cloudinary.api
import httpx

from daraji_backend.config import settings
from daraji_backend.orchestrator.photos import CLOUDINARY_PREFIX, CloudinaryPhotoStore

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def main() -> int:
    s = settings
    if not (s.CLOUDINARY_CLOUD_NAME and s.CLOUDINARY_API_KEY and s.CLOUDINARY_API_SECRET):
        print("FAIL: set CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET in backend/.env.local")
        return 1
    store = CloudinaryPhotoStore(
        s.CLOUDINARY_CLOUD_NAME, s.CLOUDINARY_API_KEY, s.CLOUDINARY_API_SECRET, s.CLOUDINARY_FOLDER
    )
    digest = hashlib.sha256(PNG_1X1).hexdigest()
    path = store.save("CHECK", digest, "png", PNG_1X1)
    print(f"uploaded   {path}")
    ok_read = store.read(path) == PNG_1X1
    print(f"signed GET {'OK' if ok_read else 'FAIL: bytes differ'}")
    public_id, _, fmt = path.removeprefix(CLOUDINARY_PREFIX).rpartition(".")
    public = f"https://res.cloudinary.com/{s.CLOUDINARY_CLOUD_NAME}/image/upload/{public_id}.{fmt}"
    status = httpx.get(public, timeout=15).status_code
    print(f"public URL {status} ({'private, good' if status in (401, 404) else 'PUBLIC: check upload type'})")
    cloudinary.api.delete_resources(
        [public_id],
        type="authenticated",
        resource_type="image",
        cloud_name=s.CLOUDINARY_CLOUD_NAME,
        api_key=s.CLOUDINARY_API_KEY,
        api_secret=s.CLOUDINARY_API_SECRET,
    )
    print("cleaned up")
    return 0 if ok_read and status in (401, 404) else 1


if __name__ == "__main__":
    sys.exit(main())
