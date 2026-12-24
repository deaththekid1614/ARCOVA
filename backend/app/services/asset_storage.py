from __future__ import annotations

from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings


class AssetStorageError(RuntimeError):
    """Raised when configured durable object storage cannot serve an asset."""


def _normalize_key(key: str) -> str:
    normalized = key.replace("\\", "/").lstrip("/")
    path = PurePosixPath(normalized)
    if not normalized or path.is_absolute() or ".." in path.parts:
        raise AssetStorageError("Invalid object storage key.")
    return str(path)


class S3AssetStorage:
    """Minimal S3-compatible storage for source and generated media assets."""

    def __init__(
        self,
        *,
        endpoint: str,
        bucket: str,
        access_key: str,
        secret_key: str,
        region: str = "us-east-1",
        key_prefix: str = "",
        client: Any = None,
    ) -> None:
        if not endpoint or not bucket or not access_key or not secret_key:
            raise AssetStorageError(
                "S3 storage requires endpoint, bucket, access key, and secret key."
            )
        self.bucket = bucket
        self.key_prefix = _normalize_key(key_prefix) if key_prefix.strip("/") else ""
        self.client = client or boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region or "us-east-1",
        )

    def _key(self, asset_key: str) -> str:
        key = _normalize_key(asset_key)
        return f"{self.key_prefix}/{key}" if self.key_prefix else key

    def upload_file(self, asset_key: str, path: Path, content_type: str) -> None:
        if not path.is_file() or path.stat().st_size <= 0:
            raise AssetStorageError("Cannot upload a missing or empty asset.")
        try:
            self.client.upload_file(
                str(path),
                self.bucket,
                self._key(asset_key),
                ExtraArgs={"ContentType": content_type},
            )
        except (BotoCoreError, ClientError, OSError) as exc:
            raise AssetStorageError("Object storage upload failed.") from exc

    def download_file(self, asset_key: str, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.download")
        try:
            self.client.download_file(
                self.bucket,
                self._key(asset_key),
                str(temporary),
            )
            if not temporary.is_file() or temporary.stat().st_size <= 0:
                raise AssetStorageError("Object storage returned an empty asset.")
            temporary.replace(path)
        except AssetStorageError:
            temporary.unlink(missing_ok=True)
            raise
        except (BotoCoreError, ClientError, OSError) as exc:
            temporary.unlink(missing_ok=True)
            raise AssetStorageError("Object storage download failed.") from exc

    def read_bytes(self, asset_key: str) -> bytes:
        try:
            response = self.client.get_object(
                Bucket=self.bucket,
                Key=self._key(asset_key),
            )
            body = response["Body"]
            try:
                return body.read()
            finally:
                body.close()
        except (BotoCoreError, ClientError, OSError, KeyError) as exc:
            raise AssetStorageError("Object storage read failed.") from exc

    def open_object(self, asset_key: str) -> tuple[BinaryIO, str | None, int | None]:
        try:
            response = self.client.get_object(
                Bucket=self.bucket,
                Key=self._key(asset_key),
            )
            return (
                response["Body"],
                response.get("ContentType"),
                response.get("ContentLength"),
            )
        except (BotoCoreError, ClientError, OSError, KeyError) as exc:
            raise AssetStorageError("Object storage read failed.") from exc

    def delete(self, asset_key: str) -> None:
        try:
            self.client.delete_object(
                Bucket=self.bucket,
                Key=self._key(asset_key),
            )
        except (BotoCoreError, ClientError) as exc:
            raise AssetStorageError("Object storage deletion failed.") from exc


@lru_cache(maxsize=1)
def get_asset_storage() -> S3AssetStorage | None:
    backend = str(getattr(settings, "ASSET_STORAGE_BACKEND", "local")).strip().lower()
    if backend in {"", "local", "filesystem"}:
        return None
    if backend not in {"s3", "s3_compatible"}:
        raise AssetStorageError(f"Unsupported asset storage backend '{backend}'.")
    return S3AssetStorage(
        endpoint=str(settings.OBJECT_STORAGE_ENDPOINT or ""),
        bucket=str(settings.OBJECT_STORAGE_BUCKET or ""),
        access_key=str(settings.OBJECT_STORAGE_ACCESS_KEY or ""),
        secret_key=str(settings.OBJECT_STORAGE_SECRET_KEY or ""),
        region=str(getattr(settings, "OBJECT_STORAGE_REGION", "us-east-1")),
        key_prefix=str(getattr(settings, "OBJECT_STORAGE_KEY_PREFIX", "")),
    )
