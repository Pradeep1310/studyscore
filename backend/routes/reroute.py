"""Destination re-routing engine — matching + AI drafting.

The tenant-facing endpoints. Admin-side CRUD + CSV import is in routes/admin.py.
"""
from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.logger import logger
from core.security import get_current_user
from core.tenancy import now_iso, student_query_filter
from models.reroute import ReengagementMessageRequest
from services.reroute import derive_budget_band, derive_student_field
from services.ai import AI_UNAVAILABLE_MESSAGE, draft_reengagement_message


router = APIRouter(tags=["reroute"])


@router.get("/students/{student_id}/rerouting-recommendations")
async def rerouting_recommendations(student_id: str, user: dict = Depends(get_current_user)):
    """Deterministic DB matching. Reads student's country_interest,
    course_interest, budget_usd → derives original_destination, student_field,
    budget_band → queries rerouting_rules → enriches with destinations +
    university_shortlists + objection_scripts. Ranks by visa_approval_rate desc.
    """
    q = {"id": student_id, **student_query_filter(user)}
    student = await db.students.find_one(q, {"_id": 0})
    if not student:
        raise HTTPException(404, "Student not found")

    original_destination = student.get("country_interest") or ""
    student_field = derive_student_field(student.get("course_interest"))
    budget_band = derive_budget_band(student.get("budget_usd"))

    rules = await db.rerouting_rules.find({
        "original_destination": original_destination,
        "student_field": student_field,
        "budget_band": budget_band,
    }, {"_id": 0}).to_list(50)

    enriched = []
    for rule in rules:
        dest_name = rule["recommended_destination"]
        dest = await db.destinations.find_one({"country_name": dest_name}, {"_id": 0})
        shortlist = await db.university_shortlists.find({
            "destination": dest_name,
            "student_field": student_field,
        }, {"_id": 0}).sort("university_name", 1).to_list(20)
        enriched.append({
            "rule_id": rule.get("id"),
            "recommended_destination": dest_name,
            "destination_details": dest,
            "reasoning": rule.get("reasoning", ""),
            "objection_scripts": rule.get("objection_scripts", []),
            "university_shortlist": shortlist,
        })

    def _rank_key(item):
        d = item.get("destination_details")
        return d["visa_approval_rate"] if d and isinstance(d.get("visa_approval_rate"), (int, float)) else -1
    enriched.sort(key=_rank_key, reverse=True)

    return {
        "student_id": student_id,
        "student_name": student.get("full_name"),
        "matched_profile": {
            "original_destination": original_destination,
            "student_field": student_field,
            "budget_band": budget_band,
        },
        "recommendations": enriched,
        "match_count": len(enriched),
    }


@router.post("/students/{student_id}/rerouting-message")
async def generate_reengagement_message(
    student_id: str,
    req: ReengagementMessageRequest,
    user: dict = Depends(get_current_user),
):
    q = {"id": student_id, **student_query_filter(user)}
    student = await db.students.find_one(q, {"_id": 0})
    if not student:
        raise HTTPException(404, "Student not found")

    rule = await db.rerouting_rules.find_one({"id": req.rule_id}, {"_id": 0})
    if not rule:
        raise HTTPException(404, "Re-routing rule not found")

    student_field = derive_student_field(student.get("course_interest"))
    dest_name = rule["recommended_destination"]
    dest = await db.destinations.find_one({"country_name": dest_name}, {"_id": 0})
    shortlist = await db.university_shortlists.find({
        "destination": dest_name,
        "student_field": student_field,
    }, {"_id": 0}).limit(5).to_list(5)

    visa_rate_text = f"{dest['visa_approval_rate']}%" if dest and dest.get("visa_approval_rate") is not None else "not specified"
    tuition_text = dest.get("tuition_range") if dest else "not specified"
    psw_text = dest.get("post_study_work") if dest else "not specified"
    intake_text = ", ".join(dest.get("intake_months", [])) if dest else "not specified"
    advantages_text = dest.get("key_advantages") if dest else "not specified"

    unis_block = "\n".join([
        f"- {u['university_name']} ({u.get('program_type', '')}, deadline: {u.get('intake_deadline', 'TBC')})"
        for u in shortlist
    ]) or "(no universities in shortlist yet)"

    fact_sheet = (
        "STRICT FACT SHEET — use ONLY the information below in the message.\n"
        "Do NOT invent universities, statistics, visa rates, tuition figures, or deadlines.\n"
        "If a fact is marked 'not specified', do NOT mention that fact at all.\n"
        "Your only job is phrasing, empathy and tone — never facts.\n"
        "\n"
        f"Student first name: {student.get('full_name', 'there').split()[0]}\n"
        f"Student's original target country: {student.get('country_interest', 'unspecified')}\n"
        f"Student's field of study: {student_field}\n"
        f"\n"
        f"Recommended re-routing destination: {dest_name}\n"
        f"Visa approval rate: {visa_rate_text}\n"
        f"Tuition range: {tuition_text}\n"
        f"Post-study work rights: {psw_text}\n"
        f"Intakes: {intake_text}\n"
        f"Key advantages: {advantages_text}\n"
        f"\n"
        f"Curated university shortlist (only these may be named):\n{unis_block}\n"
        f"\n"
        f"Counsellor reasoning (background, for tone only — do not quote verbatim):\n{rule.get('reasoning', '')}\n"
    )

    try:
        message_text = await draft_reengagement_message(
            session_id=f"reroute-{student_id}-{req.rule_id}-{req.channel}",
            channel=req.channel,
            fact_sheet=fact_sheet,
        )
    except Exception as e:
        logger.exception("re-routing message draft failed")
        raise HTTPException(502, AI_UNAVAILABLE_MESSAGE)

    # Hard server-side enforcement of WhatsApp length cap
    if req.channel == "whatsapp":
        words = message_text.split()
        if len(words) > 80:
            truncated = " ".join(words[:80])
            for term in [".", "!", "?"]:
                idx = truncated.rfind(term)
                if idx > 40:
                    truncated = truncated[: idx + 1]
                    break
            message_text = truncated

    await db.students.update_one(
        {"id": student_id},
        {"$push": {"timeline": {
            "at": now_iso(),
            "by": user["full_name"],
            "event": f"AI re-engagement message drafted ({req.channel}) for {dest_name}",
            "meta": {"rule_id": req.rule_id, "channel": req.channel},
        }}},
    )

    return {
        "channel": req.channel,
        "recommended_destination": dest_name,
        "message": message_text,
        "facts_used": {
            "visa_approval_rate": dest.get("visa_approval_rate") if dest else None,
            "tuition_range": dest.get("tuition_range") if dest else None,
            "university_count": len(shortlist),
        },
    }
