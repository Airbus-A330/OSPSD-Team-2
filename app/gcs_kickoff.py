"""Google OAuth transport for the two object operations used by Team 6 kickoff creation."""

from datetime import datetime
from typing import BinaryIO
from urllib.parse import quote

import httpx
from storage_service.config import DEFAULT_MAX_UPLOAD_BYTES  # type: ignore[import-untyped]
from storage_service.errors import (  # type: ignore[import-untyped]
    AccessDenied,
    FileAlreadyExists,
    FileNotFound,
    ProviderError,
)
from storage_service.models import FileInfo  # type: ignore[import-untyped]
from storage_service.service import FileService  # type: ignore[import-untyped]
from storage_service.shared_storage import SharedDocumentStorage  # type: ignore[import-untyped]

from app.workflow_composition import StorageCreator

ORIGIN = "https://storage.googleapis.com"
GCS_SCOPE = "https://www.googleapis.com/auth/devstorage.read_write"


def google_storage_client(token: str) -> httpx.Client:
    """Keep the user's bearer confined to Google's fixed HTTPS origin."""
    if not token:
        raise ValueError("Missing Google Cloud access token")
    return httpx.Client(
        base_url=ORIGIN,
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
        follow_redirects=False,
        trust_env=False,
    )


def can_use_bucket(client: httpx.Client, bucket: str) -> bool:
    """Check object read/create permissions without writing a test object."""
    required = {"storage.objects.create", "storage.objects.get"}
    response = client.get(
        f"/storage/v1/b/{quote(bucket, safe='')}/iam/testPermissions",
        params={"permissions": sorted(required)},
    )
    if response.status_code in (403, 404):
        return False
    response.raise_for_status()
    data = response.json()
    granted = data.get("permissions", []) if isinstance(data, dict) else []
    return isinstance(granted, list) and all(p in granted for p in required)


class _GoogleKickoffObjects:
    """Per-user object transport used exclusively by FileService.create."""

    def __init__(self, client: httpx.Client, bucket: str) -> None:
        self.client = client
        self.bucket = bucket

    def stat(self, key: str) -> FileInfo:
        try:
            response = self.client.get(
                f"/storage/v1/b/{quote(self.bucket, safe='')}/o/{quote(key, safe='')}"
            )
        except httpx.HTTPError:
            raise ProviderError("Google Cloud metadata unavailable") from None
        if response.status_code == 404:
            raise FileNotFound("Object not found")
        return self._metadata(key, response)

    def put(self, key: str, stream: BinaryIO, content_type: str) -> FileInfo:
        # The generation condition also prevents an overwrite between stat and upload.
        try:
            response = self.client.post(
                f"/upload/storage/v1/b/{quote(self.bucket, safe='')}/o",
                params={"uploadType": "media", "name": key, "ifGenerationMatch": "0"},
                content=stream.read(),
                headers={"Content-Type": content_type},
            )
        except httpx.HTTPError:
            raise ProviderError("Google Cloud upload unconfirmed") from None
        if response.status_code == 412:
            raise FileAlreadyExists("Destination already exists")
        return self._metadata(key, response)

    def _metadata(self, key: str, response: httpx.Response) -> FileInfo:
        if response.status_code in (401, 403):
            raise AccessDenied("Google Cloud access denied")
        try:
            response.raise_for_status()
            data = response.json()
            if data["bucket"] != self.bucket or data["name"] != key:
                raise ValueError
            size = int(data["size"])
            updated = datetime.fromisoformat(data["updated"])
            if size < 0 or not updated.tzinfo or not isinstance(data["etag"], str):
                raise ValueError
            return FileInfo(key, size, data.get("contentType"), data["etag"], updated)
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise ProviderError(
                "Google Cloud returned no confirmed object metadata"
            ) from None


def google_kickoff_creator(client: httpx.Client, bucket: str) -> StorageCreator:
    """Build the Team 6 create path with an owner-scoped Google OAuth transport."""
    service = FileService(
        _GoogleKickoffObjects(client, bucket), max_upload_bytes=DEFAULT_MAX_UPLOAD_BYTES
    )
    return StorageCreator(SharedDocumentStorage(service))
