"""Image upload handling.

Every upload is validated (real image, JPEG/PNG/WebP, size limit), re-encoded (strips metadata and any
embedded payload) and stored under a random name by one of two backends:

* ``local``    : files under UPLOAD_DIR, served at /uploads/...  (development)
* ``supabase`` : Supabase Storage public bucket, via its REST API (production). The service key stays on
                 the server; the database stores the resulting public https URL.

The public API of this module (save_image / delete_image) is the same for both.
"""
import logging
import uuid
from io import BytesIO
from urllib.parse import quote

import httpx
from fastapi import UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from config import settings
from utils.exceptions import BadRequestError, PayloadTooLargeError, StorageUnavailableError, UnsupportedMediaError

logger = logging.getLogger("campusbite.storage")

Image.MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard

ALLOWED_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
CONTENT_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
MAX_DIMENSIONS = {"avatars": 512, "food": 1200, "restaurants": 1600}
URL_PREFIX = "/uploads"  # local backend


# ------------------------------------------------------------------ validation (shared)
def _prepare(file: UploadFile, folder: str) -> tuple[bytes, str, str]:
    """Validate and re-encode. Returns (bytes, extension, content_type)."""
    if folder not in MAX_DIMENSIONS:
        raise ValueError("Unknown upload folder")
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLargeError(f"Image must be smaller than {settings.MAX_UPLOAD_MB} MB")
    if not data:
        raise BadRequestError("The uploaded file is empty")
    try:
        probe = Image.open(BytesIO(data))
        fmt = probe.format
        probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise UnsupportedMediaError("Only JPEG, PNG or WebP images are allowed")
        img = Image.open(BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.thumbnail((MAX_DIMENSIONS[folder],) * 2)
        if fmt == "JPEG" and img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, SyntaxError, OSError):
        raise UnsupportedMediaError("The file is not a valid image")
    out = BytesIO()
    save_kwargs = {"quality": 85} if fmt in ("JPEG", "WEBP") else {"optimize": True}
    img.save(out, format=fmt, **save_kwargs)
    return out.getvalue(), ALLOWED_FORMATS[fmt], CONTENT_TYPES[fmt]


# ------------------------------------------------------------------ local backend
def _local_save(data: bytes, ext: str, folder: str) -> str:
    name = f"{uuid.uuid4().hex}.{ext}"
    target_dir = settings.upload_path / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / name).write_bytes(data)
    return f"{URL_PREFIX}/{folder}/{name}"


def _local_delete(url_path: str) -> None:
    root = settings.upload_path.resolve()
    target = (root / url_path[len(URL_PREFIX) + 1:]).resolve()
    if root in target.parents and target.is_file():
        try:
            target.unlink()
        except OSError:
            logger.warning("Could not delete local file %s", target.name)


# ------------------------------------------------------------------ Supabase backend
def _sb_base() -> str:
    return settings.SUPABASE_URL.strip().rstrip("/") + "/storage/v1"


def _sb_headers() -> dict[str, str]:
    key = settings.SUPABASE_KEY.get_secret_value().strip()
    headers = {"apikey": key}
    # Legacy keys are JWTs and are also sent as a bearer token; the newer sb_secret_/sb_publishable_ keys are not JWTs.
    if not key.startswith(("sb_secret_", "sb_publishable_")):
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _sb_public_prefix() -> str:
    return f"{_sb_base()}/object/public/{settings.SUPABASE_BUCKET}/"


def _sb_request(method: str, path: str, **kwargs) -> httpx.Response:
    """One call to Supabase Storage with a single retry on network trouble. Never logs headers/keys."""
    last: Exception | None = None
    for attempt in (1, 2):
        try:
            with httpx.Client(timeout=settings.STORAGE_TIMEOUT_SECONDS) as client:
                return client.request(method, _sb_base() + path, headers={**_sb_headers(), **kwargs.pop("headers", {})}, **kwargs)
        except (httpx.TimeoutException, httpx.TransportError) as e:
            last = e
            logger.warning("Supabase Storage %s %s failed (attempt %d): %s", method, path.split("?")[0], attempt, type(e).__name__)
    raise StorageUnavailableError("Image storage is temporarily unavailable. Please try again.") from last


def _sb_save(data: bytes, ext: str, content_type: str, folder: str) -> str:
    object_path = f"{folder}/{uuid.uuid4().hex}.{ext}"
    resp = _sb_request("POST", f"/object/{settings.SUPABASE_BUCKET}/{quote(object_path)}", content=data,
                       headers={"Content-Type": content_type, "x-upsert": "false", "cache-control": "max-age=31536000"})
    if resp.status_code not in (200, 201):
        logger.error("Supabase Storage upload rejected: HTTP %s %s", resp.status_code, resp.text[:300])
        raise StorageUnavailableError("Image storage is temporarily unavailable. Please try again.")
    return _sb_public_prefix() + object_path


def _sb_delete(url: str) -> None:
    object_path = url[len(_sb_public_prefix()):]
    try:
        resp = _sb_request("DELETE", f"/object/{settings.SUPABASE_BUCKET}/{quote(object_path)}")
        if resp.status_code not in (200, 204, 404):
            logger.warning("Supabase Storage delete returned HTTP %s", resp.status_code)
    except StorageUnavailableError:
        logger.warning("Could not delete %s from Supabase Storage (it will be orphaned)", object_path)


def ensure_bucket() -> None:
    """Create the public bucket if it doesn't exist. Best-effort; failures are logged, not fatal."""
    try:
        resp = _sb_request("POST", "/bucket", json={
            "id": settings.SUPABASE_BUCKET, "name": settings.SUPABASE_BUCKET, "public": True,
            "file_size_limit": settings.max_upload_bytes, "allowed_mime_types": list(CONTENT_TYPES.values()),
        })
        if resp.status_code in (200, 201):
            logger.info("Created Supabase Storage bucket '%s'", settings.SUPABASE_BUCKET)
        elif resp.status_code in (400, 409) and "exist" in resp.text.lower():
            logger.info("Supabase Storage bucket '%s' already exists", settings.SUPABASE_BUCKET)
        else:
            logger.warning("Supabase bucket check returned HTTP %s: %s", resp.status_code, resp.text[:200])
    except StorageUnavailableError:
        logger.warning("Supabase Storage not reachable at startup; uploads will fail until it is")


# ------------------------------------------------------------------ public API
def save_image(file: UploadFile, folder: str) -> str:
    """Validate + store an uploaded image. Returns the URL to persist in PostgreSQL."""
    data, ext, content_type = _prepare(file, folder)
    if settings.STORAGE_BACKEND == "supabase":
        return _sb_save(data, ext, content_type, folder)
    return _local_save(data, ext, folder)


def delete_image(url: str | None) -> None:
    """Best-effort delete. Only touches files that this app's own storage produced."""
    if not url:
        return
    if url.startswith(URL_PREFIX + "/"):
        _local_delete(url)
    elif settings.STORAGE_BACKEND == "supabase" and settings.supabase_configured and url.startswith(_sb_public_prefix()):
        _sb_delete(url)
