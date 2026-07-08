"""Student documents subresource — passports, transcripts, SOPs, offer letters.

Each student carries a `documents[]` sub-array. Docs are manifests only —
we store storage URLs (Google Drive, Dropbox, S3 signed link, …) rather
than the bytes themselves.
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.logger import logger
from core.security import get_current_user
from core.tenancy import log_activity, now_iso, student_query_filter
from models.student import StudentDocumentCreate, StudentDocumentUpdate


router = APIRouter(tags=["students:documents"])


def _summary_meta(doc: dict) -> dict:
    return {
        "doc_id": doc.get("id"),
        "file_name": doc.get("file_name"),
        "doc_type": doc.get("doc_type"),
        "verification_status": doc.get("verification_status"),
    }


@router.get("/students/{student_id}/documents")
async def list_student_documents(student_id: str, user: dict = Depends(get_current_user)):
    q = {"id": student_id, **student_query_filter(user)}
    s = await db.students.find_one(q, {"_id": 0, "documents": 1})
    if s is None:
        raise HTTPException(404, "Student not found")
    return {"documents": s.get("documents") or []}


@router.post("/students/{student_id}/documents")
async def add_student_document(
    student_id: str,
    payload: StudentDocumentCreate,
    user: dict = Depends(get_current_user),
):
    q = {"id": student_id, **student_query_filter(user)}
    s = await db.students.find_one(q, {"_id": 0, "id": 1, "tenant_id": 1, "full_name": 1})
    if not s:
        raise HTTPException(404, "Student not found")

    name = payload.file_name.strip()
    if not name:
        raise HTTPException(400, "file_name is required")

    # Resolve the storage_url — prefer object_key (uploaded via presigned URL)
    # so the server owns URL generation + signing. Fall back to caller-supplied
    # storage_url for external cloud links (Drive / Dropbox / …).
    upload_meta: dict = {}
    if payload.object_key:
        from services.storage import get_driver
        driver = get_driver()
        info = driver.verify_uploaded(payload.object_key)
        if not info:
            raise HTTPException(400, "Upload not found — did the client PUT complete?")
        # Optionally cross-check the tenant embedded in the key
        if not payload.object_key.startswith(f"{s['tenant_id']}/"):
            raise HTTPException(403, "object_key does not belong to this tenant")
        storage_url = driver.generate_presigned_download(
            object_key=payload.object_key,
            tenant_id=s["tenant_id"],
            filename=name,
        )
        upload_meta = {
            "object_key": payload.object_key,
            "storage_backend": "internal",
            "size_bytes": info["size"],
            "content_type": info["content_type"],
        }
    elif payload.storage_url:
        url = payload.storage_url.strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            raise HTTPException(400, "storage_url must be an http(s) URL")
        storage_url = url
        upload_meta = {"storage_backend": "external"}
    else:
        raise HTTPException(400, "Either object_key or storage_url is required")

    doc = {
        "id": str(uuid.uuid4()),
        "file_name": name,
        "storage_url": storage_url,
        "doc_type": payload.doc_type,
        "verification_status": "pending",
        "notes": (payload.notes or "").strip() or None,
        "uploaded_at": now_iso(),
        "uploaded_by": user["id"],
        "uploaded_by_name": user["full_name"],
        "verified_at": None,
        "verified_by": None,
        "verified_by_name": None,
        **upload_meta,
    }
    event = {
        "at": now_iso(),
        "by": user["full_name"],
        "event": f"Document added: {name} ({payload.doc_type})",
    }
    await db.students.update_one(
        {"id": student_id},
        {"$push": {"documents": doc, "timeline": event},
         "$set": {"updated_at": now_iso()}},
    )
    await log_activity(
        s.get("tenant_id") or user["tenant_id"], user,
        action="student.document_added",
        target_type="student", target_id=student_id, target_name=s.get("full_name"),
        meta=_summary_meta(doc),
    )
    return doc


@router.put("/students/{student_id}/documents/{doc_id}")
async def update_student_document(
    student_id: str,
    doc_id: str,
    payload: StudentDocumentUpdate,
    user: dict = Depends(get_current_user),
):
    q = {"id": student_id, **student_query_filter(user)}
    s = await db.students.find_one(q, {"_id": 0, "id": 1, "tenant_id": 1, "full_name": 1, "documents": 1})
    if not s:
        raise HTTPException(404, "Student not found")

    docs = s.get("documents") or []
    idx = next((i for i, d in enumerate(docs) if d.get("id") == doc_id), None)
    if idx is None:
        raise HTTPException(404, "Document not found")

    changes: dict = {}
    if payload.file_name is not None:
        new_name = payload.file_name.strip()
        if not new_name:
            raise HTTPException(400, "file_name cannot be empty")
        changes[f"documents.{idx}.file_name"] = new_name
    if payload.notes is not None:
        changes[f"documents.{idx}.notes"] = payload.notes.strip() or None
    if payload.verification_status is not None:
        changes[f"documents.{idx}.verification_status"] = payload.verification_status
        if payload.verification_status == "verified":
            changes[f"documents.{idx}.verified_at"] = now_iso()
            changes[f"documents.{idx}.verified_by"] = user["id"]
            changes[f"documents.{idx}.verified_by_name"] = user["full_name"]
        elif payload.verification_status in ("rejected", "pending"):
            changes[f"documents.{idx}.verified_at"] = None
            changes[f"documents.{idx}.verified_by"] = None
            changes[f"documents.{idx}.verified_by_name"] = None

    if not changes:
        return docs[idx]

    changes["updated_at"] = now_iso()
    event = {
        "at": now_iso(),
        "by": user["full_name"],
        "event": (
            f"Document {payload.verification_status}: {docs[idx].get('file_name')}"
            if payload.verification_status
            else f"Document updated: {docs[idx].get('file_name')}"
        ),
    }
    await db.students.update_one(
        {"id": student_id},
        {"$set": changes, "$push": {"timeline": event}},
    )
    updated_doc = {
        **docs[idx],
        **{k.split(".")[-1]: v for k, v in changes.items() if k.startswith("documents.")},
    }
    if payload.verification_status:
        await log_activity(
            s["tenant_id"], user,
            action=f"student.document_{payload.verification_status}",
            target_type="student", target_id=student_id, target_name=s.get("full_name"),
            meta=_summary_meta(updated_doc),
        )
    return updated_doc


@router.delete("/students/{student_id}/documents/{doc_id}")
async def delete_student_document(
    student_id: str,
    doc_id: str,
    user: dict = Depends(get_current_user),
):
    q = {"id": student_id, **student_query_filter(user)}
    s = await db.students.find_one(q, {"_id": 0, "id": 1, "tenant_id": 1, "full_name": 1, "documents": 1})
    if not s:
        raise HTTPException(404, "Student not found")
    docs = s.get("documents") or []
    target = next((d for d in docs if d.get("id") == doc_id), None)
    if not target:
        raise HTTPException(404, "Document not found")

    event = {"at": now_iso(), "by": user["full_name"],
             "event": f"Document removed: {target.get('file_name')}"}
    await db.students.update_one(
        {"id": student_id},
        {"$pull": {"documents": {"id": doc_id}},
         "$push": {"timeline": event},
         "$set": {"updated_at": now_iso()}},
    )
    # If this document lived on our internal storage, delete the object too.
    if target.get("object_key") and target.get("storage_backend") == "internal":
        try:
            from services.storage import get_driver
            get_driver().delete_object(target["object_key"])
        except Exception:
            logger.exception("failed to delete storage object %s", target.get("object_key"))
    await log_activity(
        s["tenant_id"], user,
        action="student.document_removed",
        target_type="student", target_id=student_id, target_name=s.get("full_name"),
        meta=_summary_meta(target),
    )
    return {"ok": True}
