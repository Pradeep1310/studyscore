"""File storage — S3-style signed URLs, local disk by default.

Design: single `StorageDriver` Protocol so the same call sites work whether
we're on local disk, AWS S3, or Cloudflare R2. Today we ship `LocalDiskDriver`
which writes to `/app/backend/uploads/` and mints HMAC-signed short-lived
URLs served by `routes/uploads.py`. Flip via env `STORAGE_DRIVER=s3` (AWS S3 or Cloudflare R2).

Contract:
    generate_presigned_upload(tenant_id, filename, content_type, size) →
        {"upload_url", "object_key", "expires_at", "headers"}
    generate_presigned_download(object_key, tenant_id) → download_url
    delete_object(object_key)
    verify_uploaded(object_key) → dict(size, content_type) or None
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Protocol

from core.config import JWT_SECRET
from core.logger import logger


# --- Global limits (spec-confirmed) ---------------------------------

MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024   # 25 MB
UPLOAD_TTL_SECONDS = 15 * 60             # 15 min to complete the upload
DOWNLOAD_TTL_SECONDS = 6 * 60 * 60       # 6 h — regenerated on click

ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/jpeg", "image/jpg", "image/png", "image/webp",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",  # docx
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",        # xlsx
}


def _signing_key() -> bytes:
    """Derive a stable HMAC key from JWT_SECRET so no new env var is needed."""
    return hashlib.sha256(("erp-file-storage:" + JWT_SECRET).encode()).digest()


_SAFE_RX = re.compile(r"[^a-zA-Z0-9._-]+")


def _safe_filename(name: str) -> str:
    """Whitelist-based sanitisation for storage path segments."""
    stem = _SAFE_RX.sub("_", name or "file").strip("._")
    return stem[:120] or "file"


# --- HMAC token — same structure for upload + download -------------

def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _sign_token(*, op: str, object_key: str, tenant_id: str, exp: int) -> str:
    payload = {"op": op, "k": object_key, "t": tenant_id, "e": exp}
    payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    sig = hmac.new(_signing_key(), payload_json, hashlib.sha256).digest()
    return f"{_b64url_encode(payload_json)}.{_b64url_encode(sig)}"


def verify_token(token: str, *, expected_op: str) -> dict:
    """Constant-time-verify + expiry check. Raises ValueError on any mismatch."""
    if not token or "." not in token:
        raise ValueError("Invalid token")
    payload_b64, sig_b64 = token.split(".", 1)
    try:
        payload_json = _b64url_decode(payload_b64)
        given_sig = _b64url_decode(sig_b64)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Invalid token") from exc

    expected_sig = hmac.new(_signing_key(), payload_json, hashlib.sha256).digest()
    if not hmac.compare_digest(given_sig, expected_sig):
        raise ValueError("Invalid token")

    payload = json.loads(payload_json)
    if payload.get("op") != expected_op:
        raise ValueError("Invalid token op")
    if int(payload.get("e", 0)) < int(time.time()):
        raise ValueError("Token expired")
    return payload


# --- Storage driver interface ---------------------------------------

class StorageDriver(Protocol):
    """Only these three call sites exist in the app — keep this tight."""

    def generate_presigned_upload(
        self, *, tenant_id: str, filename: str, content_type: str, size: int,
    ) -> dict: ...
    def generate_presigned_download(
        self, *, object_key: str, tenant_id: str, filename: Optional[str] = None,
    ) -> str: ...
    def delete_object(self, object_key: str) -> None: ...
    def verify_uploaded(self, object_key: str) -> Optional[dict]: ...


# --- Local disk implementation --------------------------------------

class LocalDiskDriver:
    """Files live under `{root}/tenant/{tenant_id}/{yyyy}/{mm}/{key}`.

    `object_key` is opaque — a URL-safe uuid + safe filename. Callers never
    build object_keys manually.
    """

    def __init__(self, root: str, public_base_url: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.public_base_url = public_base_url.rstrip("/")

    # ---- internal helpers -----------------------------------------

    def _abs_path(self, object_key: str) -> Path:
        # Object key format: {tenant_id}/{yyyy}/{mm}/{uuid}-{safe_filename}
        # Reject any traversal attempts.
        if ".." in object_key or object_key.startswith("/"):
            raise ValueError("Invalid object_key")
        return self.root / object_key

    def _new_object_key(self, tenant_id: str, filename: str) -> str:
        now = datetime.now(timezone.utc)
        return (
            f"{tenant_id}/{now.year:04d}/{now.month:02d}/"
            f"{uuid.uuid4().hex[:12]}-{_safe_filename(filename)}"
        )

    # ---- interface ------------------------------------------------

    def generate_presigned_upload(
        self, *, tenant_id: str, filename: str, content_type: str, size: int,
    ) -> dict:
        if size <= 0 or size > MAX_FILE_SIZE_BYTES:
            raise ValueError(f"File size must be 1..{MAX_FILE_SIZE_BYTES} bytes")
        if content_type not in ALLOWED_CONTENT_TYPES:
            raise ValueError(f"Unsupported content_type: {content_type}")

        object_key = self._new_object_key(tenant_id, filename)
        exp = int(time.time()) + UPLOAD_TTL_SECONDS
        token = _sign_token(op="put", object_key=object_key, tenant_id=tenant_id, exp=exp)
        return {
            "upload_url": f"{self.public_base_url}/api/files/upload?token={token}",
            "object_key": object_key,
            "expires_at": exp,
            "method": "PUT",
            "headers": {"Content-Type": content_type},
            "max_size_bytes": MAX_FILE_SIZE_BYTES,
        }

    def generate_presigned_download(
        self, *, object_key: str, tenant_id: str, filename: Optional[str] = None,
    ) -> str:
        exp = int(time.time()) + DOWNLOAD_TTL_SECONDS
        token = _sign_token(op="get", object_key=object_key, tenant_id=tenant_id, exp=exp)
        # Filename hint in the URL becomes the browser's Save As default via
        # Content-Disposition set by the download handler.
        qs = f"token={token}"
        if filename:
            qs += f"&name={_b64url_encode(filename.encode())}"
        return f"{self.public_base_url}/api/files/download?{qs}"

    def delete_object(self, object_key: str) -> None:
        p = self._abs_path(object_key)
        if p.exists():
            try:
                p.unlink()
            except Exception:
                logger.exception("delete_object failed for %s", object_key)

    def verify_uploaded(self, object_key: str) -> Optional[dict]:
        p = self._abs_path(object_key)
        if not p.exists() or not p.is_file():
            return None
        ct, _ = mimetypes.guess_type(str(p))
        return {"size": p.stat().st_size, "content_type": ct or "application/octet-stream"}

    # ---- driver-internal — used by the /api/files/upload handler --

    def stream_write(self, object_key: str, chunks_iter) -> int:
        """Write chunks to disk atomically. Returns bytes written.

        Uses a random ~temp suffix + rename so a half-written file never
        appears as a completed object.
        """
        p = self._abs_path(object_key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + f".part-{secrets.token_hex(4)}")
        total = 0
        try:
            with open(tmp, "wb") as f:
                for chunk in chunks_iter:
                    total += len(chunk)
                    if total > MAX_FILE_SIZE_BYTES:
                        raise ValueError("File too large")
                    f.write(chunk)
            tmp.rename(p)
        except Exception:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
            raise
        return total

    def open_for_read(self, object_key: str):
        p = self._abs_path(object_key)
        if not p.exists():
            return None
        return p


# --- S3-compatible implementation (AWS S3 / Cloudflare R2) -----------

class S3Driver:
    """Presigned PUT/GET against any S3-compatible bucket.

    Env: S3_BUCKET (required), S3_REGION (default ap-south-1),
    S3_ENDPOINT_URL (R2: https://<account>.r2.cloudflarestorage.com),
    S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY (or AWS_* equivalents;
    omit both to use the instance/task IAM role on AWS).
    """

    def __init__(self, bucket=None, region=None, endpoint_url=None, client=None):
        self.bucket = bucket or os.environ.get("S3_BUCKET", "")
        if not self.bucket:
            raise RuntimeError("STORAGE_DRIVER=s3 requires S3_BUCKET")
        self.region = region or os.environ.get("S3_REGION") or os.environ.get("AWS_REGION") or "ap-south-1"
        self.endpoint_url = endpoint_url or os.environ.get("S3_ENDPOINT_URL") or None
        if client is not None:
            self._client = client
        else:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as exc:
                raise RuntimeError("STORAGE_DRIVER=s3 requires boto3") from exc
            kwargs = {"region_name": self.region,
                      "config": Config(signature_version="s3v4")}
            if self.endpoint_url:
                kwargs["endpoint_url"] = self.endpoint_url
            key = os.environ.get("S3_ACCESS_KEY_ID") or os.environ.get("AWS_ACCESS_KEY_ID")
            secret = os.environ.get("S3_SECRET_ACCESS_KEY") or os.environ.get("AWS_SECRET_ACCESS_KEY")
            if bool(key) != bool(secret):
                raise RuntimeError("Set both S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY, or neither (IAM role)")
            if key:
                kwargs.update(aws_access_key_id=key, aws_secret_access_key=secret)
            self._client = boto3.client("s3", **kwargs)

    def _new_object_key(self, tenant_id, filename):
        now = datetime.now(timezone.utc)
        return f"{tenant_id}/{now.year:04d}/{now.month:02d}/{uuid.uuid4().hex[:12]}-{_safe_filename(filename)}"

    @staticmethod
    def _check_tenant(object_key, tenant_id):
        if ".." in object_key or not object_key.startswith(f"{tenant_id}/"):
            raise ValueError("Invalid object_key for tenant")

    def generate_presigned_upload(self, *, tenant_id, filename, content_type, size):
        if size <= 0 or size > MAX_FILE_SIZE_BYTES:
            raise ValueError(f"File size must be 1..{MAX_FILE_SIZE_BYTES} bytes")
        if content_type not in ALLOWED_CONTENT_TYPES:
            raise ValueError(f"Unsupported content_type: {content_type}")
        object_key = self._new_object_key(tenant_id, filename)
        url = self._client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": object_key, "ContentType": content_type},
            ExpiresIn=UPLOAD_TTL_SECONDS)
        return {"upload_url": url, "object_key": object_key,
                "expires_at": int(time.time()) + UPLOAD_TTL_SECONDS,
                "method": "PUT", "headers": {"Content-Type": content_type},
                "max_size_bytes": MAX_FILE_SIZE_BYTES}

    def generate_presigned_download(self, *, object_key, tenant_id, filename=None):
        self._check_tenant(object_key, tenant_id)
        params = {"Bucket": self.bucket, "Key": object_key}
        if filename:
            params["ResponseContentDisposition"] = f'inline; filename="{_safe_filename(filename)}"'
        return self._client.generate_presigned_url("get_object", Params=params,
                                                   ExpiresIn=DOWNLOAD_TTL_SECONDS)

    def delete_object(self, object_key):
        if ".." in object_key or object_key.startswith("/"):
            raise ValueError("Invalid object_key")
        self._client.delete_object(Bucket=self.bucket, Key=object_key)

    def verify_uploaded(self, object_key):
        try:
            head = self._client.head_object(Bucket=self.bucket, Key=object_key)
        except Exception:
            return None
        return {"size": head.get("ContentLength", 0),
                "content_type": head.get("ContentType") or "application/octet-stream"}


# --- Singleton driver -----------------------------------------------

_driver: Optional[StorageDriver] = None


def get_driver() -> StorageDriver:
    global _driver
    if _driver is not None:
        return _driver

    kind = os.environ.get("STORAGE_DRIVER", "local").lower()
    if kind == "local":
        root = os.environ.get("STORAGE_LOCAL_ROOT", "/app/backend/uploads")
        # Public base URL — used to build absolute upload/download URLs. In
        # ingress-managed preview envs this must be the same host the SPA
        # already uses so cookies + CORS keep working.
        base = os.environ.get("PUBLIC_BACKEND_URL") or os.environ.get("FRONTEND_ORIGIN") or ""
        if not base:
            raise RuntimeError("PUBLIC_BACKEND_URL or FRONTEND_ORIGIN must be set for storage")
        _driver = LocalDiskDriver(root=root, public_base_url=base)
        logger.info("storage driver = local (root=%s)", root)
        return _driver

    if kind == "s3":
        _driver = S3Driver()
        logger.info("storage driver = s3 (bucket=%s endpoint=%s)",
                    _driver.bucket, _driver.endpoint_url or "aws")
        return _driver
    raise RuntimeError(f"Unknown STORAGE_DRIVER: {kind} (use local|s3)")
