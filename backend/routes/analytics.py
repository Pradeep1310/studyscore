"""Dashboard + team productivity analytics."""
from fastapi import APIRouter, Depends

from core.db import db
from core.security import get_current_user, require_roles
from core.tenancy import tenant_filter
from services.currency import tenant_currency_settings


router = APIRouter(tags=["analytics"])


@router.get("/analytics/dashboard")
async def analytics_dashboard(user: dict = Depends(get_current_user)):
    base = tenant_filter(user)
    total = await db.students.count_documents(base)
    by_segment = {}
    for seg in ["hot", "warm", "cold", "lost"]:
        by_segment[seg] = await db.students.count_documents({**base, "segment": seg})
    by_stage = {}
    stages = ["inquiry", "shortlisting", "applying", "offer", "visa", "enrolled"]
    for st in stages:
        # Legacy CSV imports stored "application" for the applying stage.
        stage_values = [st, "application"] if st == "applying" else [st]
        by_stage[st] = await db.students.count_documents(
            {**base, "stage": {"$in": stage_values}})

    enrolled = by_stage.get("enrolled", 0)
    conversion = round((enrolled / total) * 100, 1) if total else 0.0
    dormant = by_segment.get("cold", 0) + by_segment.get("lost", 0)

    recovered = await db.students.count_documents({**base, "timeline.event": {"$regex": "Recovered"}})
    # Estimate only, in the agency's own reporting currency (Settings).
    # Commission records keep their contracted currency — no conversion.
    tenant = await db.tenants.find_one(
        {"id": user.get("tenant_id")}, {"_id": 0}) if user.get("tenant_id") else None
    money = tenant_currency_settings(tenant)
    revenue_recovered = enrolled * money["avg_commission_estimate"]

    return {
        "total_students": total,
        "by_segment": by_segment,
        "by_stage": by_stage,
        "dormant_pipeline": dormant,
        "recovered_count": recovered,
        "conversion_rate": conversion,
        "revenue_recovered": revenue_recovered,
        "currency": money["currency"],
        "currency_locale": money["locale"],
        "avg_commission_estimate": money["avg_commission_estimate"],
        "funnel": [{"stage": s, "count": by_stage[s]} for s in stages],
    }


@router.get("/analytics/team")
async def team_analytics(user: dict = Depends(require_roles("agency_owner", "manager"))):
    """Per-counsellor productivity: assigned count, enrolled, conversion, avg recovery score."""
    users = await db.users.find(
        {"tenant_id": user["tenant_id"], "role": {"$in": ["counsellor", "staff", "manager", "agency_owner"]}},
        {"_id": 0, "password_hash": 0},
    ).to_list(200)
    results = []
    for u in users:
        assigned = await db.students.find(
            {"tenant_id": user["tenant_id"], "assigned_to": u["id"]}, {"_id": 0},
        ).to_list(500)
        if not assigned:
            results.append({
                "user_id": u["id"], "name": u["full_name"], "role": u["role"],
                "email": u.get("email"), "is_active": u.get("is_active", True),
                "invite_pending": bool(u.get("invite_pending")),
                "assigned": 0, "hot": 0, "enrolled": 0, "conversion": 0.0,
                "avg_score": None,
            })
            continue
        hot = sum(1 for s in assigned if s.get("segment") == "hot")
        enrolled = sum(1 for s in assigned if s.get("stage") == "enrolled")
        scores = [s.get("recovery_score") for s in assigned if isinstance(s.get("recovery_score"), int)]
        avg_score = round(sum(scores) / len(scores), 1) if scores else None
        results.append({
            "user_id": u["id"], "name": u["full_name"], "role": u["role"],
            "email": u.get("email"), "is_active": u.get("is_active", True),
            "invite_pending": bool(u.get("invite_pending")),
            "assigned": len(assigned), "hot": hot, "enrolled": enrolled,
            "conversion": round((enrolled / len(assigned)) * 100, 1),
            "avg_score": avg_score,
        })
    results.sort(key=lambda x: x["assigned"], reverse=True)
    return results
