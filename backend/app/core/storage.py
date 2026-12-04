from __future__ import annotations

import re
import uuid
from pathlib import Path

import boto3
from botocore.client import BaseClient
from botocore.exceptions import ClientError

from app.core.config import get_settings

SAFE_SEGMENT_RE = re.compile(r"[^a-zA-Z0-9._-]")


def sanitize_key_prefix(prefix: str) -> str:
    cleaned = prefix.strip("/").replace("..", "")
    segments = [SAFE_SEGMENT_RE.sub("_", seg) for seg in cleaned.split("/") if seg]
    return "/".join(segments) or "misc"


def generate_storage_key(prefix: str, extension: str) -> str:
    safe_prefix = sanitize_key_prefix(prefix)
    safe_ext = SAFE_SEGMENT_RE.sub("", extension.lstrip(".")).lower()[:12]
    uid = uuid.uuid4().hex
    return f"{safe_prefix}/{uid}.{safe_ext}" if safe_ext else f"{safe_prefix}/{uid}"


class ObjectStorageService:
    """Private S3/MinIO or restricted local object storage abstraction.

    Never exposes storage outside the authenticated backend API and strictly blocks
    path traversal.
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self._s3_client: BaseClient | None = None
        if self.settings.storage_backend == "local":
            self.settings.resolved_local_storage_root.mkdir(parents=True, exist_ok=True)

    @property
    def s3_client(self) -> BaseClient:
        if self._s3_client is None:
            self._s3_client = boto3.client(
                "s3",
                endpoint_url=self.settings.s3_endpoint_url,
                aws_access_key_id=self.settings.s3_access_key,
                aws_secret_access_key=self.settings.s3_secret_key,
                region_name=self.settings.s3_region,
                use_ssl=self.settings.s3_use_ssl,
            )
        return self._s3_client

    def _resolve_local_path(self, storage_key: str) -> Path:
        if not storage_key or ".." in storage_key or storage_key.startswith(("/", "\\")):
            raise ValueError("Invalid storage key.")
        root = self.settings.resolved_local_storage_root.resolve()
        candidate = (root / storage_key).resolve()
        if not candidate.is_relative_to(root):
            raise ValueError("Path traversal detected in storage key.")
        return candidate

    def ensure_bucket(self) -> None:
        if self.settings.storage_backend != "s3":
            self.settings.resolved_local_storage_root.mkdir(parents=True, exist_ok=True)
            return
        try:
            self.s3_client.head_bucket(Bucket=self.settings.s3_bucket_name)
        except ClientError:
            self.s3_client.create_bucket(Bucket=self.settings.s3_bucket_name)

    def put_bytes(self, storage_key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        if self.settings.storage_backend == "s3":
            self.ensure_bucket()
            self.s3_client.put_object(
                Bucket=self.settings.s3_bucket_name,
                Key=storage_key,
                Body=data,
                ContentType=content_type,
            )
            return storage_key

        target = self._resolve_local_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return storage_key

    def put_file(self, storage_key: str, file_path: Path, content_type: str = "application/octet-stream") -> str:
        if self.settings.storage_backend == "s3":
            self.ensure_bucket()
            with file_path.open("rb") as fh:
                self.s3_client.put_object(
                    Bucket=self.settings.s3_bucket_name,
                    Key=storage_key,
                    Body=fh,
                    ContentType=content_type,
                )
            return storage_key

        target = self._resolve_local_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(file_path.read_bytes())
        return storage_key

    def get_bytes(self, storage_key: str) -> bytes:
        if self.settings.storage_backend == "s3":
            resp = self.s3_client.get_object(Bucket=self.settings.s3_bucket_name, Key=storage_key)
            return resp["Body"].read()
        target = self._resolve_local_path(storage_key)
        if not target.exists():
            raise FileNotFoundError(f"Object not found: {storage_key}")
        return target.read_bytes()

    def materialize_temp_path(self, storage_key: str, temp_dir: Path) -> Path:
        """Write object bytes into an isolated temporary processing path."""
        data = self.get_bytes(storage_key)
        suffix = Path(storage_key).suffix or ".bin"
        temp_file = temp_dir / f"{uuid.uuid4().hex}{suffix}"
        temp_file.write_bytes(data)
        return temp_file

    def delete(self, storage_key: str) -> None:
        if self.settings.storage_backend == "s3":
            self.s3_client.delete_object(Bucket=self.settings.s3_bucket_name, Key=storage_key)
            return
        target = self._resolve_local_path(storage_key)
        if target.exists():
            target.unlink()


storage_service = ObjectStorageService()
