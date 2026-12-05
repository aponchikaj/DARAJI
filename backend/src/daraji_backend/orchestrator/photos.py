"""Where delivery photos live: backend disk (default) or Cloudinary.

Cloudinary assets are uploaded as type=authenticated: they have no public URL, only short signed URLs the
backend builds with the API secret. The secret never leaves the backend.
"""

from __future__ import annotations

import hashlib
import io
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import cloudinary.uploader
import cloudinary.utils
import httpx
from PIL import Image

from daraji_backend.config import Settings
from daraji_backend.merchants import core as merchant_core

CLOUDINARY_PREFIX = "cloudinary:"  # photos.path value: cloudinary:<public_id>.<format>
log = logging.getLogger(__name__)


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
        fallback: LocalPhotoStore | None = None,
    ):
        self.creds = {"cloud_name": cloud_name, "api_key": api_key, "api_secret": api_secret}
        self.folder = folder.strip("/")
        self._upload = upload
        self._get = http_get
        # a photo Cloudinary refuses (undecodable bytes, demo marker files) or cannot take (outage) is kept on
        # backend disk instead: the upload never fails and the inspection still runs
        self.fallback = fallback

    def save(self, order_id: str, digest: str, ext: str, data: bytes) -> str:
        try:
            res = self._upload(
                io.BytesIO(data),
                public_id=f"{self.folder}/{order_id}/{digest}",
                type="authenticated",
                resource_type="image",
                overwrite=True,
                **self.creds,
            )
        except Exception as exc:  # cloudinary.exceptions.Error, network errors
            if self.fallback is None:
                raise
            log.warning("cloudinary upload failed for %s (%s); photo kept on disk", order_id, type(exc).__name__)
            return self.fallback.save(order_id, digest, ext, data)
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
        if not path.startswith(CLOUDINARY_PREFIX):  # disk fallback, or saved before PHOTO_STORE=cloudinary
            if self.fallback is None:
                raise FileNotFoundError(path)
            return self.fallback.read(path)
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
            s.CLOUDINARY_CLOUD_NAME,
            s.CLOUDINARY_API_KEY,
            s.CLOUDINARY_API_SECRET,
            s.CLOUDINARY_FOLDER,
            fallback=LocalPhotoStore(s.PHOTO_DIR),
        )
    return LocalPhotoStore(s.PHOTO_DIR)


# --- perceptual hash (AI-59): dHash with Pillow only ----------------------------------------------------------
# 64-bit difference hash: grayscale 9x8, one bit per horizontal neighbour pair. Survives recompression and
# resizing; not large crops or rotation. Pure code, never an LLM; a hit only adds a fraud signal (-> human).

Image.MAX_IMAGE_PIXELS = 50_000_000  # untrusted uploads: refuse decompression bombs (upload is capped at 8 MB)
PHASH_MAX_DISTANCE = 5  # Hamming distance <= this counts as the same picture
_FLAT_RANGE = 16  # grayscale range below this: too little information, the hash would collide


def dhash(data: bytes) -> str | None:
    """16-hex-char dHash, or None for bytes that are not a decodable image (demo marker files) or flat images."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.draft("L", (64, 64))  # JPEG: decode at a reduced size, much faster
            if im.width * im.height > Image.MAX_IMAGE_PIXELS:
                # Pillow only raises above 2x the cap (between 1x and 2x it warns and decodes everything):
                # a huge PNG/WebP would block for seconds. No hash, like any undecodable upload.
                return None
            px = im.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()
    except Exception:  # noqa: BLE001 - any decode problem means "no hash", never a failed upload
        return None
    if max(px) - min(px) < _FLAT_RANGE:
        return None
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


_CATALOG_HASHES: dict[tuple[str, int], str | None] = {}


def catalog_phashes(data_dir: Path | None = None) -> dict[str, str]:
    """product_id -> dHash of its catalog reference photo (AI-56 `image` field). Empty when no photos exist."""
    out = {}
    for pid, path in merchant_core.catalog_images(data_dir or merchant_core.DATA_DIR).items():
        key = (str(path), path.stat().st_mtime_ns)
        if key not in _CATALOG_HASHES:
            _CATALOG_HASHES[key] = dhash(path.read_bytes())
        if h := _CATALOG_HASHES[key]:
            out[pid] = h
    return out


# --- EXIF soft signal (AI-61) ---------------------------------------------------------------------------------
# A hint for the human reviewer only: never a fraud signal, never a state change. Missing EXIF is normal
# (browsers and messengers strip it) and says nothing. Only the capture time is read: never GPS or device data.

EXIF_EARLIER_THAN_DELIVERY = timedelta(hours=24)  # EXIF time has no timezone: anything under a day is noise
EXIF_IN_THE_FUTURE = timedelta(hours=24)
_EXIF_IFD, _DATETIME_ORIGINAL, _DATETIME = 0x8769, 0x9003, 0x0132


def exif_time(data: bytes) -> datetime | None:
    """Capture time from the EXIF block read at open (JPEG APP1, WebP/PNG chunk before the pixels).

    Never im.getexif(): for a PNG it decodes every pixel to look for a trailing eXIf chunk (seconds per photo).
    """
    try:
        with Image.open(io.BytesIO(data)) as im:
            block = im.info.get("exif")
        if not block:
            return None
        exif = Image.Exif()
        exif.load(block)
        raw = exif.get_ifd(_EXIF_IFD).get(_DATETIME_ORIGINAL) or exif.get(_DATETIME)
        return datetime.strptime(str(raw).strip("\x00 "), "%Y:%m:%d %H:%M:%S") if raw else None
    except Exception:  # noqa: BLE001 - unreadable or malformed EXIF is "no EXIF"
        return None


_FORMAT_MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def sniff_mime(data: bytes) -> str | None:
    """The real type of an upload from its header (no pixel decode); None when it is not a JPEG/PNG/WebP image.

    The browser's Content-Type follows the file name: a PNG named .jpg arrives as image/jpeg, and the vision
    APIs reject an image whose bytes do not match its declared type.
    """
    try:
        with Image.open(io.BytesIO(data)) as im:
            return _FORMAT_MIME.get(im.format or "")
    except Exception:  # noqa: BLE001 - not an image (demo marker files): keep the declared type
        return None


def analyze(
    data: bytes, delivered_at: datetime | None, now: datetime
) -> tuple[str, str | None, str | None, dict | None]:
    """(sha256, real mime or None, dHash or None, EXIF note or None): the CPU part of an upload, run off the loop."""
    return hashlib.sha256(data).hexdigest(), sniff_mime(data), dhash(data), exif_note(data, delivered_at, now)


def _naive(t: datetime) -> datetime:
    return t.astimezone(UTC).replace(tzinfo=None) if t.tzinfo else t


def exif_note(data: bytes, delivered_at: datetime | None, now: datetime) -> dict | None:
    """{exif_time, days_before_delivery | days_in_future, note_ka} when the EXIF capture time does not fit."""
    taken = exif_time(data)
    if taken is None:
        return None
    if taken > _naive(now) + EXIF_IN_THE_FUTURE:
        days = (taken - _naive(now)).days
        note = f"EXIF თარიღი {taken.date()} მომავალშია ({days} დღით; რბილი ნიშანი, არა მტკიცებულება)"
        return {"exif_time": taken.isoformat(), "days_in_future": days, "note_ka": note}
    if delivered_at is not None and taken < _naive(delivered_at) - EXIF_EARLIER_THAN_DELIVERY:
        days = (_naive(delivered_at) - taken).days
        note = f"EXIF თარიღი {taken.date()} მიტანამდე {days} დღით ადრეა (რბილი ნიშანი, არა მტკიცებულება)"
        return {"exif_time": taken.isoformat(), "days_before_delivery": days, "note_ka": note}
    return None
