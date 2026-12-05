"""Where delivery photos live: backend disk (default) or Cloudinary.

Cloudinary assets are uploaded as type=authenticated: they have no public URL, only short signed URLs the
backend builds with the API secret. The secret never leaves the backend.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import cloudinary.uploader
import cloudinary.utils
import httpx

from daraji_backend.config import Settings

CLOUDINARY_PREFIX = "cloudinary:"  # photos.path value: cloudinary:<public_id>.<format>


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


class CloudinaryPhotoStore:
    def __init__(
        self,
        cloud_name: str,
        api_key: str,
        api_secret: str,
        folder: str,
        upload: Callable[..., dict[str, Any]] = cloudinary.uploader.upload,
        http_get: Callable[..., httpx.Response] = httpx.get,
    ):
        self.creds = {"cloud_name": cloud_name, "api_key": api_key, "api_secret": api_secret}
        self.folder = folder.strip("/")
        self._upload = upload
        self._get = http_get

    def save(self, order_id: str, digest: str, ext: str, data: bytes) -> str:
        res = self._upload(
            io.BytesIO(data),
            public_id=f"{self.folder}/{order_id}/{digest}",
            type="authenticated",
            resource_type="image",
            overwrite=True,
            **self.creds,
        )
        return f"{CLOUDINARY_PREFIX}{res['public_id']}.{res.get('format') or ext}"

    def signed_url(self, path: str) -> str:
        public_id, _, fmt = path.removeprefix(CLOUDINARY_PREFIX).rpartition(".")
        url, _ = cloudinary.utils.cloudinary_url(
            public_id,
            type="authenticated",
            resource_type="image",
            format=fmt,
            sign_url=True,
            secure=True,
            **self.creds,
        )
        return url

    def read(self, path: str) -> bytes:
        r = self._get(self.signed_url(path), timeout=15)
        r.raise_for_status()
        return r.content


def make_photo_store(s: Settings) -> PhotoStore:
    if s.PHOTO_STORE == "cloudinary":
        missing = [
            k for k in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET") if not getattr(s, k)
        ]
        if missing:
            raise RuntimeError(f"PHOTO_STORE=cloudinary needs {', '.join(missing)} in backend/.env.local")
        return CloudinaryPhotoStore(
            s.CLOUDINARY_CLOUD_NAME, s.CLOUDINARY_API_KEY, s.CLOUDINARY_API_SECRET, s.CLOUDINARY_FOLDER
        )
    return LocalPhotoStore(s.PHOTO_DIR)
