from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.config import settings
from app.services.asset_storage import AssetStorageError, get_asset_storage

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".pptx": "pptx"}

# loose MIME checks — browsers/OS sometimes send generic types
ALLOWED_MIMES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/octet-stream",
    "application/zip",
    "application/x-zip-compressed",
}

MAX_UPLOAD_BYTES = settings.MAX_UPLOAD_MB * 1024 * 1024


class SourceStorageError(ValueError):
    pass


@dataclass
class StoredSource:
    file_type: str
    file_size_bytes: int
    checksum_sha256: str
    storage_key: str


def get_source_storage_root() -> Path:
    root = Path(settings.SOURCE_STORAGE_DIR)
    if not root.is_absolute():
        # backend/app/services/source_storage.py -> parents[2] is backend/
        root = Path(__file__).resolve().parents[2] / root
    return root.resolve()


def _sanitize_filename(filename: str) -> str:
    base = Path(filename or "module").name
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return base[:180] or "module"


def detect_file_type(filename: str, content_type: str | None) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise SourceStorageError(
            f"Unsupported file extension '{ext or 'none'}'. Allowed: PDF, DOCX, PPTX."
        )

    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        if ct and ct not in ALLOWED_MIMES:
            raise SourceStorageError(f"Unsupported content type '{ct}'.")

    return ALLOWED_EXTENSIONS[ext]


def validate_signature(file_type: str, data: bytes) -> None:
    if not data:
        raise SourceStorageError("Uploaded file is empty.")
    if file_type == "pdf":
        if not data.startswith(b"%PDF"):
            raise SourceStorageError("File signature does not match PDF.")
    elif file_type in {"docx", "pptx"}:
        if not data.startswith(b"PK\x03\x04"):
            raise SourceStorageError(f"File signature does not match {file_type.upper()} (ZIP container).")


def validate_upload(
    *,
    filename: str,
    content_type: str | None,
    data: bytes,
) -> tuple[str, str]:
    """Returns (file_type, sanitized_original_filename)."""
    file_type = detect_file_type(filename, content_type)
    if len(data) > MAX_UPLOAD_BYTES:
        raise SourceStorageError(
            f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_MB} MB."
        )
    validate_signature(file_type, data)
    return file_type, _sanitize_filename(filename)


def compute_checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_source_file(
    *,
    filename: str,
    content_type: str | None,
    data: bytes,
) -> StoredSource:
    file_type, safe_name = validate_upload(
        filename=filename,
        content_type=content_type,
        data=data,
    )
    checksum = compute_checksum(data)
    key_prefix = uuid.uuid4().hex[:12]
    storage_key = f"{key_prefix}/{safe_name}"

    root = get_source_storage_root()
    target = (root / storage_key).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise SourceStorageError("Invalid storage path.") from exc

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)

    try:
        storage = get_asset_storage()
        if storage is not None:
            storage.upload_file(
                storage_key,
                target,
                "application/" + file_type
                if file_type == "pdf"
                else (
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    if file_type == "docx"
                    else "application/vnd.openxmlformats-officedocument.presentationml.presentation"
                ),
            )
    except AssetStorageError as exc:
        target.unlink(missing_ok=True)
        raise SourceStorageError(
            "Source document could not be stored durably."
        ) from exc

    return StoredSource(
        file_type=file_type,
        file_size_bytes=len(data),
        checksum_sha256=checksum,
        storage_key=storage_key,
    )


def resolve_source_path(storage_key: str | None) -> Path | None:
    if not storage_key:
        return None
    posix = PurePosixPath(storage_key.replace("\\", "/").lstrip("/"))
    if posix.is_absolute() or ".." in posix.parts:
        return None
    root = get_source_storage_root()
    candidate = (root / str(posix)).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def read_source_file(storage_key: str) -> bytes:
    path = resolve_source_path(storage_key)
    if path is None:
        raise SourceStorageError("Stored source file not found.")
    if path.is_file():
        return path.read_bytes()
    try:
        storage = get_asset_storage()
        if storage is not None:
            data = storage.read_bytes(storage_key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return data
    except AssetStorageError as exc:
        raise SourceStorageError("Stored source file not found.") from exc
    raise SourceStorageError("Stored source file not found.")


def delete_source_file(storage_key: str | None) -> bool:
    path = resolve_source_path(storage_key)
    deleted = False
    if path is not None and path.is_file():
        path.unlink()
        deleted = True
    storage = get_asset_storage()
    if storage is not None and storage_key:
        try:
            storage.delete(storage_key)
            deleted = True
        except AssetStorageError:
            pass
    return deleted
