from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from app.config import settings
from app.services.asset_storage import AssetStorageError
from app.services.media import (
    normalize_asset_key,
    open_remote_media_asset,
    resolve_media_file,
)

router = APIRouter(prefix="/media", tags=["media"])

DEFAULT_MEDIA_TOKEN_TTL_SECONDS = 900  # 15 minutes


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _sign_payload(payload_b64: str) -> str:
    signature = hmac.new(
        settings.JWT_SIGNING_KEY.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return _b64url_encode(signature)


def create_media_token(
    asset_key: str,
    expires_seconds: int = DEFAULT_MEDIA_TOKEN_TTL_SECONDS,
) -> str:
    normalized = normalize_asset_key(asset_key)
    if normalized is None:
        raise ValueError("Invalid asset key")

    payload = {
        "k": normalized,
        "exp": int(time.time()) + int(expires_seconds),
    }
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    )
    signature = _sign_payload(payload_b64)
    return f"{payload_b64}.{signature}"


def verify_media_token(token: str) -> str | None:
    try:
        payload_b64, signature = token.split(".", 1)
    except ValueError:
        return None

    expected = _sign_payload(payload_b64)
    if not hmac.compare_digest(signature, expected):
        return None

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError):
        return None

    exp = payload.get("exp")
    key = payload.get("k")
    if not isinstance(exp, int) or not isinstance(key, str):
        return None
    if exp < int(time.time()):
        return None

    return normalize_asset_key(key)


def build_signed_media_url(
    asset_key: str | None,
    expires_seconds: int = DEFAULT_MEDIA_TOKEN_TTL_SECONDS,
) -> str | None:
    normalized = normalize_asset_key(asset_key)
    if normalized is None:
        return None
    token = create_media_token(normalized, expires_seconds=expires_seconds)
    return f"{settings.MEDIA_BASE_URL.rstrip('/')}/{normalized}?token={token}"


@router.get("/{asset_key:path}")
def stream_media_file(
    asset_key: str,
    token: str | None = Query(default=None, description="Signed media token"),
) -> FileResponse:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing media token",
        )

    requested_key = normalize_asset_key(asset_key)
    if requested_key is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid media key",
        )

    token_key = verify_media_token(token)
    if token_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired media token",
        )

    if token_key != requested_key:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Media token does not match requested asset",
        )

    path, media_type = resolve_media_file(requested_key)
    if path is not None:
        return FileResponse(path=path, media_type=media_type)

    try:
        remote = open_remote_media_asset(requested_key)
    except AssetStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Media asset not found",
        ) from exc
    if remote is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Media asset not found",
        )

    body, remote_media_type, content_length = remote
    headers = {"Content-Length": str(content_length)} if content_length else None
    return StreamingResponse(
        body,
        media_type=remote_media_type or media_type,
        headers=headers,
        background=BackgroundTask(body.close),
    )
