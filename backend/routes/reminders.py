"""Reminders — per-student due-date nudges."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import get_current_user
from core.tenancy import now_iso, tenant_filter, student_query_filter
from models.reminder import ReminderCreate


router = APIRouter(tags=["reminders"])


@router.post("/reminders")
async def create_reminder(req: ReminderCreate, user: dict = Depends(get_current_user)):
    q = {"id": req.student_id, **student_query_filter(user)}
    student = await db.students.find_one(q, {"_id": 0})
    if not student:
        raise HTTPException(404, "Student not found")
    reminder = {
        "id": str(uuid.uuid4()),
        "tenant_id": user["tenant_id"],
        "student_id": req.student_id,
        "student_name": student["full_name"],
        "due_at": req.due_at,
        "note": req.note or "",
        "completed": False,
        "created_by": user["id"],
        "created_by_name": user["full_name"],
        "created_at": now_iso(),
    }
    await db.reminders.insert_one(reminder)
    await db.students.update_one({"id": req.student_id}, {"$push": {"timeline": {
        "at": now_iso(), "by": user["full_name"],
        "event": f"Reminder set for {req.due_at[:10]}: {req.note or ''}".strip(),
    }}})
    reminder.pop("_id", None)
    return reminder


@router.get("/reminders")
async def list_reminders(scope: str = "all", user: dict = Depends(get_current_user)):
    """scope=all|due_today|overdue|upcoming"""
    base = tenant_filter(user)
    base["completed"] = False
    items = await db.reminders.find(base, {"_id": 0}).sort("due_at", 1).to_list(500)

    today = datetime.now(timezone.utc).date().isoformat()
    now_ts = datetime.now(timezone.utc).isoformat()

    def _parse(d):
        return d[:10] if d else ""

    if scope == "due_today":
        items = [r for r in items if _parse(r["due_at"]) == today]
    elif scope == "overdue":
        items = [r for r in items if r["due_at"] < now_ts and _parse(r["due_at"]) != today]
    elif scope == "upcoming":
        items = [r for r in items if r["due_at"] > now_ts]
    return items


@router.put("/reminders/{reminder_id}/complete")
async def complete_reminder(reminder_id: str, user: dict = Depends(get_current_user)):
    q = {"id": reminder_id, **tenant_filter(user)}
    res = await db.reminders.update_one(q, {"$set": {"completed": True, "completed_at": now_iso()}})
    if res.matched_count == 0:
        raise HTTPException(404, "Reminder not found")
    return {"ok": True}
