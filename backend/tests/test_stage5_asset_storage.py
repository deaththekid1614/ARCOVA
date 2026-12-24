from __future__ import annotations

from pathlib import Path
from io import BytesIO

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers.media import create_media_token
from app.services.asset_storage import AssetStorageError, S3AssetStorage


class FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def upload_file(self, filename, bucket, key, ExtraArgs):
        self.objects[key] = Path(filename).read_bytes()

    def download_file(self, bucket, key, filename):
        Path(filename).write_bytes(self.objects[key])

    def get_object(self, Bucket, Key):
        from io import BytesIO

        return {
            "Body": BytesIO(self.objects[Key]),
            "ContentType": "video/mp4",
            "ContentLength": len(self.objects[Key]),
        }

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)


def test_s3_storage_upload_read_download_and_delete(tmp_path):
    client = FakeS3Client()
    storage = S3AssetStorage(
        endpoint="https://objects.example.test",
        bucket="arcova",
        access_key="test-access",
        secret_key="test-secret",
        key_prefix="test-prefix",
        client=client,
    )
    source = tmp_path / "scene.mp4"
    source.write_bytes(b"video bytes")

    storage.upload_file("video/course/scene.mp4", source, "video/mp4")
    assert storage.read_bytes("video/course/scene.mp4") == b"video bytes"

    destination = tmp_path / "nested" / "scene.mp4"
    storage.download_file("video/course/scene.mp4", destination)
    assert destination.read_bytes() == b"video bytes"

    storage.delete("video/course/scene.mp4")
    assert "test-prefix/video/course/scene.mp4" not in client.objects


def test_s3_storage_rejects_path_traversal(tmp_path):
    storage = S3AssetStorage(
        endpoint="https://objects.example.test",
        bucket="arcova",
        access_key="test-access",
        secret_key="test-secret",
        client=FakeS3Client(),
    )

    with pytest.raises(AssetStorageError, match="Invalid object storage key"):
        storage.read_bytes("video/../private.mp4")


def test_signed_media_route_streams_remote_asset_when_local_copy_is_missing(
    tmp_path,
    monkeypatch,
):
    from app.config import settings
    from app.services import media

    class RemoteStorage:
        def open_object(self, asset_key):
            payload = b"remote video bytes"
            return BytesIO(payload), "video/mp4", len(payload)

    monkeypatch.setattr(settings, "MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setattr(media, "get_asset_storage", lambda: RemoteStorage())
    key = "video/course/lesson.mp4"
    response = TestClient(app).get(
        f"/media/{key}",
        params={"token": create_media_token(key)},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert response.content == b"remote video bytes"
