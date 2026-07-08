"""AI Counsellor Assistant — 5 discrete Claude Sonnet 4.5 tasks."""
from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.logger import logger
from core.security import get_current_user
from core.tenancy import now_iso, student_query_filter
from models.ai import AICounsellorRequest
from services.ai import build_profile_block, run_counsellor_task


router = APIRouter(tags=["ai"])


@router.post("/ai/counsellor")
async def ai_counsellor(req: AICounsellorRequest, user: dict = Depends(get_current_user)):
    q = {"id": req.student_id, **student_query_filter(user)}
    student = await db.students.find_one(q, {"_id": 0})
    if not student:
        raise HTTPException(404, "Student not found")

    profile = build_profile_block(student)
    if req.extra_context:
        profile += f"\nAdditional context from counsellor: {req.extra_context}\n"

    try:
        text = await run_counsellor_task(
            session_id=f"counsellor-{req.student_id}-{req.task}",
            task=req.task,
            profile_text=profile,
        )
    except Exception as e:
        logger.exception("AI call failed")
        raise HTTPException(502, f"AI counsellor temporarily unavailable: {e}")

    await db.students.update_one(
        {"id": req.student_id},
        {"$push": {"timeline": {
            "at": now_iso(),
            "by": user["full_name"],
            "event": f"AI Counsellor: {req.task}",
        }}},
    )
    return {"task": req.task, "output": text, "student_id": req.student_id}
