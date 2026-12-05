"""D06: delivery photos on the backend disk or in Cloudinary (private, signed URLs)."""

from __future__ import annotations

import httpx
import pytest

from daraji_backend.config import Settings
from daraji_backend.orchestrator.photos import (
    CloudinaryPhotoStore,
    LocalPhotoStore,
    make_photo_store,
)

DIGEST = "ab" * 32


def test_local_store_roundtrip(tmp_path):
    store = LocalPhotoStore(str(tmp_path / "photos"))
    path = store.save("ORD-1", DIGEST, "jpg", b"img")
    assert path.endswith("ORD-1-abababababab.jpg")
    assert store.read(path) == b"img"


def _cloud_store(calls: list, body: bytes = b"img") -> CloudinaryPhotoStore:
    def fake_upload(file, **options):
        calls.append(("upload", file.read(), options))
        return {"public_id": options["public_id"], "format": "jpg"}

    def fake_get(url, **kwargs):
        calls.append(("get", url, kwargs))
        return httpx.Response(200, content=body, request=httpx.Request("GET", url))

    return CloudinaryPhotoStore("demo", "123", "secret", "daraji/deliveries/", upload=fake_upload, http_get=fake_get)


def test_cloudinary_upload_is_private_and_named_by_hash():
    calls: list = []
    path = _cloud_store(calls).save("ORD-1", DIGEST, "jpg", b"img")
    assert path == f"cloudinary:daraji/deliveries/ORD-1/{DIGEST}.jpg"
    kind, data, options = calls[0]
    assert kind == "upload" and data == b"img"
    assert options["type"] == "authenticated" and options["resource_type"] == "image"
    assert options["public_id"] == f"daraji/deliveries/ORD-1/{DIGEST}"
    assert options["cloud_name"] == "demo" and options["api_secret"] == "secret"


def test_cloudinary_read_uses_signed_authenticated_url():
    calls: list = []
    store = _cloud_store(calls)
    path = store.save("ORD-1", DIGEST, "jpg", b"img")
    assert store.read(path) == b"img"
    url = calls[1][1]
    assert url.startswith("https://res.cloudinary.com/demo/image/authenticated/s--")
    assert url.endswith(f"/daraji/deliveries/ORD-1/{DIGEST}.jpg")
    assert "secret" not in url


def test_cloudinary_needs_credentials(tmp_path):
    s = Settings(_env_file=None, PHOTO_STORE="cloudinary", PHOTO_DIR=str(tmp_path))
    with pytest.raises(RuntimeError, match="CLOUDINARY_CLOUD_NAME"):
        make_photo_store(s)


def test_default_is_local(tmp_path):
    s = Settings(_env_file=None, PHOTO_DIR=str(tmp_path))
    assert isinstance(make_photo_store(s), LocalPhotoStore)
