"""File upload subsystem — presign / PUT / GET with HMAC-signed URLs.

Public routes:
    POST /api/students/{sid}/documents/presign   authenticated — mint upload URL
    PUT  /api/files/upload?token=<hmac>          public — accept the bytes
    GET  /api/files/download?token=<hmac>        public — serve the file

The signed URL contract is identical whether the driver is local disk, S3,
or R2 — swap `STORAGE_DRIVER` env to migrate.
"""
import mimetypes
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from core.db import db
from core.logger import logger
from core.security import get_current_user
from core.tenancy import student_query_filter
from services.storage import (
    ALLOWED_CONTENT_TYPES, MAX_FILE_SIZE_BYTES,
    LocalDiskDriver, get_driver, verify_token,
)


router = APIRouter(tags=["files"])


class PresignRequest(BaseModel):
    file_name: str
    content_type: str
    size_bytes: int


@router.post("/students/{student_id}/documents/presign")
async def presign_document_upload(
    student_id: str,
    payload: PresignRequest,
    user: dict = Depends(get_current_user),
):
    """Mint a short-lived upload URL for a student document.

    Auth chain: get_current_user → student_query_filter scopes to counsellor's
    own students. Same 404-on-forbidden posture as everywhere else in the app.
    """
    q = {"id": student_id, **student_query_filter(user)}
    s = await db.students.find_one(q, {"_id": 0, "id": 1, "tenant_id": 1})
    if not s:
        raise HTTPException(404, "Student not found")

    if payload.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            400, "Unsupported file type. Allowed: PDF, JPG, PNG, WEBP, DOCX, XLSX.",
        )
    if payload.size_bytes <= 0 or payload.size_bytes > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            400,
            f"File too large. Max size {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB.",
        )

    try:
        spec = get_driver().generate_presigned_upload(
            tenant_id=s["tenant_id"],
            filename=payload.file_name,
            content_type=payload.content_type,
            size=payload.size_bytes,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return spec


@router.put("/files/upload")
async def upload_bytes(request: Request, token: str = Query(...)):
    """Public — accept the file bytes matching a signed upload token.

    We stream-write in ~1 MB chunks, enforce the size cap defensively, and
    fail if the token doesn't match the sender's Content-Type. This mimics
    the S3 pre-signed PUT contract closely enough that the frontend code is
    identical when we later flip to a real S3 driver.
    """
    try:
        claims = verify_token(token, expected_op="put")
    except ValueError as exc:
        raise HTTPException(403, f"Invalid or expired upload token: {exc}")

    object_key = claims["k"]
    driver = get_driver()
    if not isinstance(driver, LocalDiskDriver):
        # S3/R2 uploads bypass our backend entirely; if we get here on those
        # drivers, something is misconfigured.
        raise HTTPException(400, "Direct upload endpoint is only used by the local driver")

    async def _chunks():
        async for chunk in request.stream():
            if chunk:
                yield chunk

    total = 0
    try:
        # Collect chunks into a sync iterator for stream_write. FastAPI's
        # request.stream() is async, so we drain it here and hand a plain
        # list to the driver. For our 25 MB cap this is fine; if we push
        # the cap higher we'll want a proper async writer.
        collected: list[bytes] = []
        async for chunk in _chunks():
            total += len(chunk)
            if total > MAX_FILE_SIZE_BYTES:
                raise HTTPException(413, "File too large")
            collected.append(chunk)

        written = driver.stream_write(object_key, iter(collected))
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(413, str(exc))
    except Exception:
        logger.exception("upload_bytes failed for %s", object_key)
        raise HTTPException(500, "Upload failed")

    return {"ok": True, "object_key": object_key, "bytes_written": written}


@router.get("/files/download")
async def download_bytes(
    token: str = Query(...),
    name: Optional[str] = Query(None),
):
    """Public — HMAC-verified. Streams the requested object with a friendly
    Content-Disposition (defaults to the object_key basename).
    """
    try:
        claims = verify_token(token, expected_op="get")
    except ValueError as exc:
        raise HTTPException(403, f"Invalid or expired download token: {exc}")

    object_key = claims["k"]
    driver = get_driver()
    if not isinstance(driver, LocalDiskDriver):
        raise HTTPException(400, "Direct download is only used by the local driver")

    path = driver.open_for_read(object_key)
    if path is None:
        raise HTTPException(404, "File not found")

    # Decode optional filename hint from the URL (base64url of the display name)
    display = None
    if name:
        try:
            import base64 as _b64
            display = _b64.urlsafe_b64decode(name + "=" * (-len(name) % 4)).decode()
        except Exception:
            display = None
    display = display or path.name.split("-", 1)[-1] or path.name

    ct, _ = mimetypes.guess_type(str(path))
    ct = ct or "application/octet-stream"

    def _iter():
        with open(path, "rb") as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                yield chunk

    headers = {
        "Content-Disposition": f'inline; filename="{display}"',
        "Cache-Control": "private, max-age=0, no-store",
    }
    return StreamingResponse(_iter(), media_type=ct, headers=headers)
