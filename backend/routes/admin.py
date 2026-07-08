"""Super-admin routes — agency oversight + destination knowledge-base CRUD.

Includes:
    /admin/agencies                     tenant table
    /admin/platform-stats               platform KPI tiles
    /admin/destinations                 CRUD + CSV import + clear-all
    /admin/rerouting-rules              CRUD + CSV import + clear-all
    /admin/university-shortlists        CRUD + CSV import + clear-all
    /admin/reroute/field-options        distinct field/band values (dropdown fill)
"""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import require_roles
from core.tenancy import now_iso
from models.reroute import (
    DestinationModel, ReroutingRuleModel, UniversityShortlistModel,
    RerouteCSVImportRequest,
)
from services.reroute import (
    parse_destinations_csv, parse_rules_csv, parse_shortlists_csv,
)


router = APIRouter(tags=["admin"])


# ---------- Platform KPIs -------------------------------------------

@router.get("/admin/agencies")
async def list_agencies(user: dict = Depends(require_roles("super_admin"))):
    tenants = await db.tenants.find({}, {"_id": 0}).to_list(500)
    for t in tenants:
        t["user_count"] = await db.users.count_documents({"tenant_id": t["id"]})
        t["student_count"] = await db.students.count_documents({"tenant_id": t["id"]})
    return tenants


@router.get("/admin/platform-stats")
async def platform_stats(user: dict = Depends(require_roles("super_admin"))):
    return {
        "total_agencies": await db.tenants.count_documents({}),
        "total_users": await db.users.count_documents({"role": {"$ne": "super_admin"}}),
        "total_students": await db.students.count_documents({}),
        "enrolled_students": await db.students.count_documents({"stage": "enrolled"}),
    }


# ---------- Destinations CRUD ---------------------------------------

@router.get("/admin/destinations")
async def list_destinations(user: dict = Depends(require_roles("super_admin"))):
    return await db.destinations.find({}, {"_id": 0}).sort("country_name", 1).to_list(500)


@router.post("/admin/destinations")
async def create_destination(payload: DestinationModel, user: dict = Depends(require_roles("super_admin"))):
    doc = payload.model_dump()
    doc["id"] = str(uuid.uuid4())
    doc["created_at"] = now_iso()
    await db.destinations.insert_one(doc)
    doc.pop("_id", None)
    return doc


@router.delete("/admin/destinations/all")
async def clear_destinations(user: dict = Depends(require_roles("super_admin"))):
    res = await db.destinations.delete_many({})
    return {"deleted": res.deleted_count}


@router.put("/admin/destinations/{dest_id}")
async def update_destination(dest_id: str, payload: DestinationModel, user: dict = Depends(require_roles("super_admin"))):
    res = await db.destinations.update_one({"id": dest_id}, {"$set": payload.model_dump()})
    if res.matched_count == 0:
        raise HTTPException(404, "Destination not found")
    return await db.destinations.find_one({"id": dest_id}, {"_id": 0})


@router.delete("/admin/destinations/{dest_id}")
async def delete_destination(dest_id: str, user: dict = Depends(require_roles("super_admin"))):
    res = await db.destinations.delete_one({"id": dest_id})
    if res.deleted_count == 0:
        raise HTTPException(404, "Destination not found")
    return {"ok": True}


# ---------- Rerouting rules CRUD -------------------------------------

@router.get("/admin/rerouting-rules")
async def list_rerouting_rules(user: dict = Depends(require_roles("super_admin"))):
    return await db.rerouting_rules.find({}, {"_id": 0}).sort("original_destination", 1).to_list(500)


@router.post("/admin/rerouting-rules")
async def create_rerouting_rule(payload: ReroutingRuleModel, user: dict = Depends(require_roles("super_admin"))):
    doc = payload.model_dump()
    doc["id"] = str(uuid.uuid4())
    doc["created_at"] = now_iso()
    await db.rerouting_rules.insert_one(doc)
    doc.pop("_id", None)
    return doc


@router.delete("/admin/rerouting-rules/all")
async def clear_rerouting_rules(user: dict = Depends(require_roles("super_admin"))):
    res = await db.rerouting_rules.delete_many({})
    return {"deleted": res.deleted_count}


@router.put("/admin/rerouting-rules/{rule_id}")
async def update_rerouting_rule(rule_id: str, payload: ReroutingRuleModel, user: dict = Depends(require_roles("super_admin"))):
    res = await db.rerouting_rules.update_one({"id": rule_id}, {"$set": payload.model_dump()})
    if res.matched_count == 0:
        raise HTTPException(404, "Rule not found")
    return await db.rerouting_rules.find_one({"id": rule_id}, {"_id": 0})


@router.delete("/admin/rerouting-rules/{rule_id}")
async def delete_rerouting_rule(rule_id: str, user: dict = Depends(require_roles("super_admin"))):
    res = await db.rerouting_rules.delete_one({"id": rule_id})
    if res.deleted_count == 0:
        raise HTTPException(404, "Rule not found")
    return {"ok": True}


# ---------- University shortlists CRUD ------------------------------

@router.get("/admin/university-shortlists")
async def list_university_shortlists(
    destination: Optional[str] = None,
    student_field: Optional[str] = None,
    user: dict = Depends(require_roles("super_admin")),
):
    q = {}
    if destination:
        q["destination"] = destination
    if student_field:
        q["student_field"] = student_field
    return await db.university_shortlists.find(q, {"_id": 0}).sort("university_name", 1).to_list(500)


@router.post("/admin/university-shortlists")
async def create_university_shortlist(payload: UniversityShortlistModel, user: dict = Depends(require_roles("super_admin"))):
    doc = payload.model_dump()
    doc["id"] = str(uuid.uuid4())
    doc["created_at"] = now_iso()
    await db.university_shortlists.insert_one(doc)
    doc.pop("_id", None)
    return doc


@router.delete("/admin/university-shortlists/all")
async def clear_university_shortlists(user: dict = Depends(require_roles("super_admin"))):
    res = await db.university_shortlists.delete_many({})
    return {"deleted": res.deleted_count}


@router.put("/admin/university-shortlists/{sid}")
async def update_university_shortlist(sid: str, payload: UniversityShortlistModel, user: dict = Depends(require_roles("super_admin"))):
    res = await db.university_shortlists.update_one({"id": sid}, {"$set": payload.model_dump()})
    if res.matched_count == 0:
        raise HTTPException(404, "Shortlist entry not found")
    return await db.university_shortlists.find_one({"id": sid}, {"_id": 0})


@router.delete("/admin/university-shortlists/{sid}")
async def delete_university_shortlist(sid: str, user: dict = Depends(require_roles("super_admin"))):
    res = await db.university_shortlists.delete_one({"id": sid})
    if res.deleted_count == 0:
        raise HTTPException(404, "Shortlist entry not found")
    return {"ok": True}


# ---------- CSV imports (all three collections) ---------------------

@router.post("/admin/destinations/import")
async def import_destinations(req: RerouteCSVImportRequest, user: dict = Depends(require_roles("super_admin"))):
    parsed, skipped = await parse_destinations_csv(req.csv_text)
    if not req.execute:
        return {"preview": parsed[:5], "total_rows": len(parsed), "would_skip": skipped}
    created = 0
    for doc in parsed:
        doc["id"] = str(uuid.uuid4())
        doc["created_at"] = now_iso()
        await db.destinations.insert_one(doc)
        created += 1
    return {"created": created, "skipped": skipped}


@router.post("/admin/rerouting-rules/import")
async def import_rerouting_rules(req: RerouteCSVImportRequest, user: dict = Depends(require_roles("super_admin"))):
    parsed, skipped = await parse_rules_csv(req.csv_text)
    if not req.execute:
        return {"preview": parsed[:5], "total_rows": len(parsed), "would_skip": skipped}
    created = 0
    for doc in parsed:
        doc["id"] = str(uuid.uuid4())
        doc["created_at"] = now_iso()
        await db.rerouting_rules.insert_one(doc)
        created += 1
    return {"created": created, "skipped": skipped}


@router.post("/admin/university-shortlists/import")
async def import_university_shortlists(req: RerouteCSVImportRequest, user: dict = Depends(require_roles("super_admin"))):
    parsed, skipped = await parse_shortlists_csv(req.csv_text)
    if not req.execute:
        return {"preview": parsed[:5], "total_rows": len(parsed), "would_skip": skipped}
    created = 0
    for doc in parsed:
        doc["id"] = str(uuid.uuid4())
        doc["created_at"] = now_iso()
        await db.university_shortlists.insert_one(doc)
        created += 1
    return {"created": created, "skipped": skipped}


# ---------- Dropdown fill helper ------------------------------------

@router.get("/admin/reroute/field-options")
async def get_field_options(user: dict = Depends(require_roles("super_admin"))):
    """Distinct student_field + budget_band values in use, so admin dropdowns
    reflect any new options added via CSV import."""
    rules_fields = await db.rerouting_rules.distinct("student_field") or []
    shortlist_fields = await db.university_shortlists.distinct("student_field") or []
    bands = await db.rerouting_rules.distinct("budget_band") or []
    canonical_fields = {"IT", "Engineering", "Business", "Medical", "Hospitality", "Other"}
    canonical_bands = {"Low", "Medium", "High"}
    return {
        "student_fields": sorted(canonical_fields | set(rules_fields) | set(shortlist_fields)),
        "budget_bands": sorted(canonical_bands | set(bands), key=lambda x: (
            0 if x == "Low" else 1 if x == "Medium" else 2 if x == "High" else 99
        )),
    }
