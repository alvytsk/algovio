"""Object storage on Garage, through its S3-compatible API.

Garage stores what does not belong in PostgreSQL: test bundles today, and user
attachments, exports, execution artefacts and large logs as those arrive.

boto3 is synchronous, so every call is pushed to a thread. That is cheaper than
adding an async S3 client dependency for the handful of calls this milestone
makes, and it keeps the event loop free.
"""

from __future__ import annotations

import asyncio
import json
import logging
from functools import lru_cache
from typing import Any

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from algovio_contracts import TestBundle
from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

# boto3 clients are built dynamically and have no static type without the
# separate `boto3-stubs` package, which is not worth a dependency here.
S3Client = Any


class ObjectStorageError(RuntimeError):
    """Object storage was unreachable or rejected the request."""


class ObjectStorage:
    """Thin wrapper over the bucket Algovio owns."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def bucket(self) -> str:
        return self._settings.s3_bucket

    def _client(self) -> S3Client:
        return _build_client(
            self._settings.s3_endpoint_url,
            self._settings.s3_region,
            self._settings.s3_access_key_id,
            self._settings.s3_secret_access_key,
        )

    async def ensure_bucket(self) -> None:
        """Create the bucket if it does not exist. Safe to call repeatedly."""
        await asyncio.to_thread(self._ensure_bucket_sync)

    def _ensure_bucket_sync(self) -> None:
        client = self._client()
        try:
            client.head_bucket(Bucket=self.bucket)
            return
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code not in {"404", "NoSuchBucket", "403"}:
                raise ObjectStorageError(f"cannot reach bucket {self.bucket}: {exc}") from exc
        except BotoCoreError as exc:
            raise ObjectStorageError(f"cannot reach object storage: {exc}") from exc

        try:
            client.create_bucket(Bucket=self.bucket)
            logger.info("created bucket %s", self.bucket)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                raise ObjectStorageError(f"cannot create bucket {self.bucket}: {exc}") from exc

    async def put_json(self, key: str, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        await asyncio.to_thread(self._put_sync, key, body)

    def _put_sync(self, key: str, body: bytes) -> None:
        try:
            self._client().put_object(
                Bucket=self.bucket, Key=key, Body=body, ContentType="application/json"
            )
        except (ClientError, BotoCoreError) as exc:
            raise ObjectStorageError(f"cannot write {key}: {exc}") from exc

    async def get_json(self, key: str) -> dict[str, Any]:
        return await asyncio.to_thread(self._get_sync, key)

    def _get_sync(self, key: str) -> dict[str, Any]:
        try:
            response = self._client().get_object(Bucket=self.bucket, Key=key)
            payload = json.loads(response["Body"].read())
        except (ClientError, BotoCoreError) as exc:
            raise ObjectStorageError(f"cannot read {key}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise ObjectStorageError(f"{key} is not valid JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise ObjectStorageError(f"{key} is not a JSON object")
        return payload


@lru_cache
def _build_client(endpoint: str, region: str, access_key: str, secret_key: str) -> S3Client:
    """One client per credential set. boto3 clients are thread-safe."""
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        # Garage serves path-style URLs; virtual-host style would require
        # wildcard DNS that a local compose stack does not have.
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )


class TestBundleStore:
    """Reads test bundles, with an in-process cache.

    Bundles are immutable: their key contains the problem version, and
    publishing a new version writes a new key. Caching them is therefore safe
    and saves a round trip on every execution of a popular problem.
    """

    def __init__(self, storage: ObjectStorage | None = None, max_entries: int = 64) -> None:
        self._storage = storage or ObjectStorage()
        self._cache: dict[str, TestBundle] = {}
        self._max_entries = max_entries

    async def get(self, ref: str) -> TestBundle:
        cached = self._cache.get(ref)
        if cached is not None:
            return cached
        payload = await self._storage.get_json(ref)
        bundle = TestBundle.model_validate(payload)
        if len(self._cache) >= self._max_entries:
            self._cache.pop(next(iter(self._cache)))
        self._cache[ref] = bundle
        return bundle

    async def get_if_exists(self, ref: str) -> TestBundle | None:
        """Read a bundle, or ``None`` when the key is absent."""
        try:
            return await self.get(ref)
        except ObjectStorageError:
            return None

    async def put(self, ref: str, bundle: TestBundle) -> None:
        await self._storage.put_json(ref, bundle.model_dump(by_alias=True, mode="json"))
        self._cache[ref] = bundle
