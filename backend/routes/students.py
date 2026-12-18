"""Student CRUD + kanban move + assign + purge + CSV import + recovery score.
Documents subresource lives in `routes/documents.py`.
"""
import csv as _csv
import io as _io
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from core.db import db
from core.logger import logger
from core.pagination import paginate
from core.security import get_current_user, require_roles
from core.tenancy import (
    log_activity,
    now_iso,
    tenant_filter,
    student_query_filter,
)
from models.student import (
    StudentCreate,
    StudentUpdate,
    KanbanMove,
    AssignRequest,
    CSVImportRequest,
    MarketingConsentRequest,
    compute_is_minor,
)
from services.dedup import find_duplicate_student, norm_email
from services.routing import route_one
from services.ai import compute_recovery_score
from services.billing import enforce_students_cap

router = APIRouter(tags=["students"])


# --- List / Read / Create / Update / Delete ----------------------
@router.get("/students")
async def list_students(
    segment: Optional[str] = None,
    stage: Optional[str] = None,
    search: Optional[str] = None,
    assigned: Optional[str] = None,   # 'me' | user_id | 'unassigned'
    limit: Optional[int] = None,
    offset: int = 0,
    user: dict = Depends(get_current_user),
):
    q = student_query_filter(user)   # counsellors: only their assigned students
    if segment:
        q["segment"] = segment
    if stage:
        q["stage"] = stage
    if search:
        q["full_name"] = {"$regex": search, "$options": "i"}
    if user["role"] == "counsellor":
        # Scope is server-owned: the assigned param can never widen it.
        q["assigned_to"] = user["id"]
    elif assigned == "me":
        q["assigned_to"] = user["id"]
    elif assigned == "unassigned":
        q["assigned_to"] = None
    elif assigned:
        q["assigned_to"] = assigned
        
    return await paginate(db.students, q, "created_at", -1, limit, offset)


@router.post("/students")
async def create_student(payload: StudentCreate, user: dict = Depends(get_current_user)):
    if user["role"] == "super_admin":
        raise HTTPException(400, "Super admin cannot create students directly")
        
    doc = payload.model_dump()
    
    # --- Plan cap check: refuse if this write would exceed the tenant's plan ---
    cap_err = await enforce_students_cap(user["tenant_id"])
    if cap_err:
        raise HTTPException(status_code=402, detail=cap_err)
        
    # --- Deduplication: 409 with the existing record ---
    existing = await find_duplicate_student(
        user["tenant_id"], doc.get("email"), doc.get("phone"),
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "duplicate_student",
                "message": "A student with this email or phone already exists.",
                "existing": existing,
            },
        )
        
    # Auto-route (never raises)
    target = await route_one(user["tenant_id"], doc.get("country_interest") or "")
    
    if doc.get("email"):
        doc["email"] = norm_email(doc["email"])
        
    doc.update({
        "id": str(uuid.uuid4()),
        "tenant_id": user["tenant_id"],
        "assigned_to": target["id"] if target else None,
        "assigned_to_name": target["full_name"] if target else None,
        "is_minor": compute_is_minor(doc.get("date_of_birth")),
        "created_by": user["id"],
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "timeline": [{"at": now_iso(), "by": user["full_name"], "event": "Student created"}],
    })
    
    await db.students.insert_one(doc)
    doc.pop("_id", None)
    return doc


@router.get("/students/{student_id}")
async def get_student(student_id: str, user: dict = Depends(get_current_user)):
    q = {"id": student_id, **student_query_filter(user)}
    s = await db.students.find_one(q, {"_id": 0})
    if not s:
        raise HTTPException(404, "Student not found")
    return s


@router.put("/students/{student_id}")
async def update_student(student_id: str, payload: StudentUpdate, user: dict = Depends(get_current_user)):
    q = {"id": student_id, **student_query_filter(user)}
    old = await db.students.find_one(q, {"_id": 0, "id": 1, "tenant_id": 1, "full_name": 1, "segment": 1, "stage": 1})
    if not old:
        raise HTTPException(404, "Student not found")
        
    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    if "date_of_birth" in updates:
        updates["is_minor"] = compute_is_minor(updates["date_of_birth"])
        
    if "segment" in updates and "segment_locked" not in updates:
        updates["segment_locked"] = True
    updates["updated_at"] = now_iso()
    event = {"at": now_iso(), "by": user["full_name"], "event": f"Updated: {', '.join(updates.keys())}"}
    
    await db.students.update_one(q, {"$set": updates, "$push": {"timeline": event}})
    s = await db.students.find_one(q, {"_id": 0})
    
    # Ads sync trigger (best-effort; never breaks the request)
    if "segment" in updates and updates["segment"] != old.get("segment"):
        from integrations.google_ads.triggers import on_student_segment_change
        await on_student_segment_change(db, s, old.get("segment"), updates["segment"])
        await log_activity(
            old["tenant_id"], user, action="student.segment_changed",
            target_type="student", target_id=student_id, target_name=old.get("full_name"),
            meta={"from": old.get("segment"), "to": updates["segment"]},
        )
        
    if "stage" in updates and updates["stage"] != old.get("stage"):
        await log_activity(
            old["tenant_id"], user, action="student.stage_changed",
            target_type="student", target_id=student_id, target_name=old.get("full_name"),
            meta={"from": old.get("stage"), "to": updates["stage"]},
        )
        
    return s
@router.put("/students/{student_id}/marketing-consent")
async def set_marketing_consent(student_id: str, req: MarketingConsentRequest,
                                user: dict = Depends(get_current_user)):
    """Record explicit consent grant/withdrawal; withdrawal buffers ads removal."""
    q = {"id": student_id, **student_query_filter(user)}
    s = await db.students.find_one(q, {"_id": 0})
    if not s:
        raise HTTPException(404, "Student not found")
    consent = {
        "granted": req.granted is True,
        "granted_at": now_iso() if req.granted else (s.get("marketing_consent") or {}).get("granted_at"),
        "withdrawn_at": None if req.granted else now_iso(),
        "source": req.source or "crm",
        "version": req.version or "unspecified",
        "recorded_at": now_iso(),
        "recorded_by": user["id"],
    }
    await db.students.update_one(q, {"$set": {"marketing_consent": consent, "updated_at": now_iso()},
        "$push": {"timeline": {"at": now_iso(), "by": user["full_name"],
                   "event": "Marketing consent granted" if req.granted else "Marketing consent withdrawn"}}})
    if not req.granted:
        s["marketing_consent"] = consent
        from integrations.google_ads.triggers import on_consent_withdrawal
        await on_consent_withdrawal(db, s)
    return {"ok": True, "marketing_consent": consent}


@router.delete("/students/{student_id}")
async def delete_student(student_id: str, user: dict = Depends(get_current_user)):
    q = {"id": student_id, **student_query_filter(user)}
    res = await db.students.delete_one(q)
    if res.deleted_count == 0:
        raise HTTPException(404, "Student not found")
    return {"ok": True}


# --- Kanban move (segment or stage) ---------------------------------
@router.post("/kanban/move")
async def kanban_move(req: KanbanMove, user: dict = Depends(get_current_user)):
    q = {"id": req.student_id, **student_query_filter(user)}
    valid = {
        "segment": ["hot", "warm", "cold", "lost"],
        "stage": ["inquiry", "shortlisting", "applying", "offer", "visa", "enrolled"],
    }
    if req.value not in valid[req.dimension]:
        raise HTTPException(400, "Invalid value")
        
    old = await db.students.find_one(q, {"_id": 0, "id": 1, "tenant_id": 1, "segment": 1})
    if not old:
        raise HTTPException(404, "Student not found")
        
    await db.students.update_one(q, {
        "$set": {req.dimension: req.value, "updated_at": now_iso(),
                 **({"segment_locked": True} if req.dimension == "segment" else {})},
        "$push": {"timeline": {
            "at": now_iso(), "by": user["full_name"],
            "event": f"Moved on Kanban: {req.dimension} → {req.value}",
        }},
    })
    
    if req.dimension == "segment" and req.value != old.get("segment"):
        s = await db.students.find_one(q, {"_id": 0})
        from integrations.google_ads.triggers import on_student_segment_change
        await on_student_segment_change(db, s, old.get("segment"), req.value)
        
    return {"ok": True}


# --- Assign a counsellor to the student -----------------------------
@router.put("/students/{student_id}/assign")
async def assign_student(student_id: str, req: AssignRequest, user: dict = Depends(get_current_user)):
    q = {"id": student_id, **student_query_filter(user)}
    s = await db.students.find_one(q, {"_id": 0})
    if not s:
        raise HTTPException(404, "Student not found")


    assignee_name = "Unassigned"
    if req.user_id:
        assignee = await db.users.find_one({"id": req.user_id, "tenant_id": user["tenant_id"]})
        if not assignee:
            raise HTTPException(404, "Assignee not found")
        assignee_name = assignee["full_name"]
        
    await db.students.update_one(q, {
        "$set": {
            "assigned_to": req.user_id,
            "assigned_to_name": assignee_name if req.user_id else None,
            "updated_at": now_iso(),
        },
        "$push": {"timeline": {
            "at": now_iso(), "by": user["full_name"],
            "event": f"Assigned to {assignee_name}",
        }},
    })
    return {"ok": True, "assigned_to": req.user_id, "assigned_to_name": assignee_name if req.user_id else None}


# --- Recovery Score (AI 0-100 likelihood) --------------------------
@router.post("/students/{student_id}/recovery-score")
async def compute_score(student_id: str, user: dict = Depends(get_current_user)):
    q = {"id": student_id, **student_query_filter(user)}
    student = await db.students.find_one(q, {"_id": 0})
    if not student:
        raise HTTPException(404, "Student not found")
    try:
        result = await compute_recovery_score(student)
    except Exception as e:
        logger.exception("score failed")
        raise HTTPException(502, f"Scoring failed: {e}")
        
    await db.students.update_one({"id": student_id}, {"$set": {
        "recovery_score": result["score"],
        "recovery_reason": result["reason"],
        "recovery_scored_at": now_iso(),
    }})
    return result


# --- CSV Bulk Import ------------------------------------------------
@router.post("/students/import")
async def import_students(
    req: CSVImportRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    reader = _csv.DictReader(_io.StringIO(req.csv_text))
    created = 0
    duplicates = 0
    errors: list[str] = []
    
    # Plan cap pre-flight — refuse whole batch if it would blow past the cap
    from services.billing import plan_limit, get_tenant_plan
    plan = await get_tenant_plan(user["tenant_id"])
    limit = plan_limit(plan, "students")
    current_count = await db.students.count_documents({"tenant_id": user["tenant_id"]})
    remaining = max(0, limit - current_count) if limit < 10**8 else None
    
    for i, row in enumerate(reader, start=2):
        # Cap check per row — stop importing once cap is reached
        if remaining is not None and created >= remaining:
            errors.append(f"row {i}: skipped — plan cap of {limit} students reached")
            continue
        try:
            name = (row.get("full_name") or row.get("name") or "").strip()
            if not name:
                errors.append(f"row {i}: missing full_name")
                continue
                
            email_raw = (row.get("email") or "").strip() or None
            phone_raw = (row.get("phone") or "").strip() or None
            
            if email_raw or phone_raw:
                existing = await find_duplicate_student(user["tenant_id"], email_raw, phone_raw)
                if existing:
                    duplicates += 1
                    errors.append(
                        f"row {i}: duplicate — existing student '{existing.get('full_name')}' "
                        f"(id={existing.get('id')})"
                    )
                    continue
                    
            country = (row.get("country_interest") or row.get("country") or "").strip()
            target = await route_one(user["tenant_id"], country)
            dob_raw = (row.get("date_of_birth") or row.get("dob") or "").strip() or None
            
            doc = {
                "id": str(uuid.uuid4()), "tenant_id": user["tenant_id"], "full_name": name,
                "email": norm_email(email_raw),
                "phone": phone_raw,
                "country_interest": country or None,
                "course_interest": (row.get("course_interest") or row.get("course") or "").strip() or None,
                "budget_usd": int(row["budget_usd"]) if (row.get("budget_usd") or "").isdigit() else None,
                "segment": (row.get("segment") or "warm").strip().lower(),
                "stage": (row.get("stage") or "inquiry").strip().lower(),
                "notes": (row.get("notes") or "").strip() or None,
                "source": (row.get("source") or "csv_import").strip(),
                "assigned_to": target["id"] if target else None,
                "assigned_to_name": target["full_name"] if target else None,
                "date_of_birth": dob_raw,
                "is_minor": compute_is_minor(dob_raw),
                "created_by": user["id"], "created_at": now_iso(), "updated_at": now_iso(),
                "timeline": [{
                    "at": now_iso(), "by": user["full_name"],
                    "event": f"Imported via CSV{' -> auto-routed to ' + target['full_name'] if target else ''}",
                }],
            }
            await db.students.insert_one(doc)
            created += 1
        except Exception as e:
            errors.append(f"row {i}: {e}")
            
    return {"created": created, "duplicates": duplicates, "errors": errors[:20]}



# --- COMPLIANCE PURGE (GDPR / DPDP right-to-be-forgotten) -----------
@router.delete("/students/{student_id}/purge")
async def purge_student(
    student_id: str,
    user: dict = Depends(require_roles("agency_owner")),
):
    """Hard-delete + ads-audience-remove. Non-recoverable.
    Steps: load → compute SHA-256 hashes of email/phone (before delete) →
    buffer `remove` op to every ads provider with pre_hashed_identifiers →
    write audit log → hard-delete student → FK cleanup on reminders.
    """
    from integrations.google_ads.normalize import (
        normalize_email, normalize_phone_india_default, sha256_hex,
    )
    
    q = {"id": student_id, "tenant_id": user["tenant_id"]}
    student = await db.students.find_one(q, {"_id": 0})
    if not student:
        raise HTTPException(404, "Student not found")
        
    pre_hashed: list[dict] = []
    email_norm = normalize_email(student.get("email"))
    phone_norm = normalize_phone_india_default(student.get("phone"))
    
    if email_norm or phone_norm:
        entry = {"student_id": student_id}
        if email_norm:
            entry["email_sha256"] = sha256_hex(email_norm)
        if phone_norm:
            entry["phone_sha256"] = sha256_hex(phone_norm)
        pre_hashed.append(entry)
        
    now = now_iso()
    providers_notified: list[str] = []
    
    if pre_hashed:
        for provider in ("google_ads", "meta_ads"):
            await db.sync_buffer.update_one(
                {"tenant_id": user["tenant_id"], "provider": provider, "op": "remove"},
                {
                    "$setOnInsert": {
                        "tenant_id": user["tenant_id"],
                        "provider": provider,
                        "op": "remove",
                        "created_at": now,
                        "trigger": "compliance_purge",
                    },
                    "$addToSet": {
                        "student_ids": student_id,
                        "pre_hashed_identifiers": {"$each": pre_hashed},
                    },
                    "$set": {"updated_at": now},
                },
                upsert=True,
            )
            providers_notified.append(provider)
            
    await log_activity(
        tenant_id=user["tenant_id"], actor=user,
        action="student.purged", target_type="student",
        target_id=student_id, target_name=student.get("full_name"),
        meta={
            "email_present": bool(email_norm),
            "phone_present": bool(phone_norm),
            "providers_notified": providers_notified,
        },
    )
    
    await db.students.delete_one({"id": student_id, "tenant_id": user["tenant_id"]})
    await db.reminders.delete_many({"student_id": student_id, "tenant_id": user["tenant_id"]})
    
    logger.info(
        "student.purged tenant=%s student=%s providers=%s",
        user["tenant_id"], student_id, providers_notified,
    )
    
    return {
        "ok": True,
        "purged": True,
        "providers_notified": providers_notified,
        "hashed_identifiers_queued_for_removal": len(pre_hashed),
    }
