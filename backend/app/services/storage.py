"""File storage: local disk or S3-compatible (AWS S3, MinIO). S3 objects use server-side encryption (AES-256)."""

import tempfile
import uuid
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from ..config import get_settings


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        p = Path(key)
        if p.is_absolute():  # rows written by Phase 1/2 stored absolute paths
            return p
        resolved = (self.root / p).resolve()
        if self.root.resolve() not in resolved.parents:
            raise ValueError("invalid storage key")
        return resolved

    def put(self, key: str, data: bytes) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._path(key).write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    @contextmanager
    def local_copy(self, key: str):
        yield self._path(key)


class S3Storage:
    def __init__(
        self,
        bucket: str,
        endpoint_url: str = "",
        region: str = "us-east-1",
        access_key: str = "",
        secret_key: str = "",
        sse: str = "AES256",
    ):
        import boto3

        kwargs = {"region_name": region}
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url
        if access_key:
            kwargs.update(aws_access_key_id=access_key, aws_secret_access_key=secret_key)
        self.client = boto3.client("s3", **kwargs)
        self.bucket = bucket
        self.sse = sse

    def put(self, key: str, data: bytes) -> None:
        extra = {} if self.sse in ("", "none") else {"ServerSideEncryption": self.sse}
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, **extra)

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    @contextmanager
    def local_copy(self, key: str):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / Path(key).name
            p.write_bytes(self.get(key))
            yield p


@lru_cache
def get_storage():
    s = get_settings()
    if s.storage_backend == "s3":
        return S3Storage(s.s3_bucket, s.s3_endpoint_url, s.s3_region, s.s3_access_key, s.s3_secret_key, s.s3_sse)
    return LocalStorage(s.storage_dir)


def new_key(ext: str) -> str:
    return f"{uuid.uuid4().hex}.{ext}"  # server-generated: no path traversal via filenames
