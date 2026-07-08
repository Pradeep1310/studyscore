"""Routing rule config + bulk auto-assign for unassigned leads."""
import uuid
from fastapi import APIRouter, Depends

from core.db import db
from core.security import get_current_user, require_roles
from core.tenancy import now_iso
from models.routing import RoutingRuleUpdate


router = APIRouter(tags=["routing"])


@router.get("/routing/rule")
async def get_routing_rule(user: dict = Depends(get_current_user)):
    rule = await db.routing_rules.find_one({"tenant_id": user["tenant_id"]}, {"_id": 0})
    if not rule:
        rule = {
            "id": str(uuid.uuid4()),
            "tenant_id": user["tenant_id"],
            "strategy": "least_busy",
            "country_specialists": {},
        }
        await db.routing_rules.insert_one(rule)
        rule.pop("_id", None)
    return rule


@router.put("/routing/rule")
async def update_routing_rule(
    req: RoutingRuleUpdate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    await db.routing_rules.update_one(
        {"tenant_id": user["tenant_id"]},
        {"$set": {"strategy": req.strategy, "country_specialists": req.country_specialists}},
        upsert=True,
    )
    return {"ok": True}


@router.post("/routing/auto-assign-unassigned")
async def auto_assign_unassigned(user: dict = Depends(require_roles("agency_owner", "manager"))):
    rule = await db.routing_rules.find_one({"tenant_id": user["tenant_id"]}, {"_id": 0}) or {
        "strategy": "least_busy", "country_specialists": {},
    }
    counsellors = await db.users.find(
        {"tenant_id": user["tenant_id"], "role": {"$in": ["counsellor", "staff"]}},
        {"_id": 0, "password_hash": 0},
    ).to_list(100)
    if not counsellors:
        return {"assigned": 0}
    unassigned = await db.students.find(
        {"tenant_id": user["tenant_id"], "assigned_to": None},
        {"_id": 0},
    ).to_list(500)
    rr_idx = 0
    assigned_count = 0
    for s in unassigned:
        target = None
        if rule["strategy"] == "country_match" and rule.get("country_specialists", {}).get(s.get("country_interest", "")):
            uid = rule["country_specialists"][s["country_interest"]]
            target = next((c for c in counsellors if c["id"] == uid), None)
        if not target and rule["strategy"] == "round_robin":
            target = counsellors[rr_idx % len(counsellors)]
            rr_idx += 1
        if not target:
            loads = []
            for c in counsellors:
                cnt = await db.students.count_documents({"tenant_id": user["tenant_id"], "assigned_to": c["id"]})
                loads.append((cnt, c))
            loads.sort(key=lambda x: x[0])
            target = loads[0][1]
        await db.students.update_one(
            {"id": s["id"]},
            {"$set": {
                "assigned_to": target["id"],
                "assigned_to_name": target["full_name"],
                "updated_at": now_iso(),
            }, "$push": {"timeline": {
                "at": now_iso(),
                "by": "System (auto-route)",
                "event": f"Auto-assigned to {target['full_name']} via {rule['strategy']}",
            }}},
        )
        assigned_count += 1
    return {"assigned": assigned_count, "strategy": rule["strategy"]}
