from __future__ import annotations

import mimetypes
from pathlib import Path, PurePosixPath

from app.config import settings
from app.services.asset_storage import AssetStorageError, get_asset_storage


def get_media_root() -> Path:
    root = Path(settings.MEDIA_DIR)
    if not root.is_absolute():
        # backend/app/services/media.py -> parents[2] is backend/
        root = Path(__file__).resolve().parents[2] / root
    return root.resolve()


ALLOWED_PREFIXES = ("audio/", "video/", "subtitles/")


def normalize_asset_key(asset_key: str | None) -> str | None:
    if not asset_key:
        return None
    key = asset_key.strip().replace("\\", "/").lstrip("/")
    if not key:
        return None

    # Reject traversal and absolute paths
    posix = PurePosixPath(key)
    if posix.is_absolute() or ".." in posix.parts:
        return None
    if not key.startswith(ALLOWED_PREFIXES):
        return None
    return str(posix)


def safe_media_path(asset_key: str | None) -> Path | None:
    key = normalize_asset_key(asset_key)
    if key is None:
        return None

    media_root = get_media_root()
    candidate = (media_root / key).resolve()
    try:
        candidate.relative_to(media_root)
    except ValueError:
        return None
    return candidate


def media_url_for_key(asset_key: str | None) -> str | None:
    key = normalize_asset_key(asset_key)
    if key is None:
        return None
    return f"{settings.MEDIA_BASE_URL.rstrip('/')}/{key}"


def guess_media_type(path: Path) -> str:
    if path.suffix.lower() == ".vtt":
        return "text/vtt; charset=utf-8"
    if path.suffix.lower() == ".json":
        return "application/json"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def resolve_media_file(asset_key: str | None) -> tuple[Path | None, str]:
    path = safe_media_path(asset_key)
    if path is None or not path.is_file():
        return None, "application/octet-stream"
    return path, guess_media_type(path)


def upload_media_asset(asset_key: str) -> bool:
    key = normalize_asset_key(asset_key)
    if key is None:
        raise AssetStorageError("Invalid media asset key.")
    storage = get_asset_storage()
    if storage is None:
        return False
    path = safe_media_path(key)
    if path is None:
        raise AssetStorageError("Invalid media asset path.")
    storage.upload_file(key, path, guess_media_type(path))
    return True


def open_remote_media_asset(asset_key: str) -> tuple[object, str | None, int | None] | None:
    key = normalize_asset_key(asset_key)
    if key is None:
        return None
    storage = get_asset_storage()
    if storage is None:
        return None
    body, content_type, content_length = storage.open_object(key)
    return body, content_type or guess_media_type(Path(key)), content_length
