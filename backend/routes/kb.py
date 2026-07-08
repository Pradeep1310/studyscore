"""Knowledge base — countries, universities, SOPs (shared across tenants)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import get_current_user


router = APIRouter(tags=["knowledge-base"])


@router.get("/kb/countries")
async def list_countries(user: dict = Depends(get_current_user)):
    return await db.countries.find({}, {"_id": 0}).sort("name", 1).to_list(200)


@router.get("/kb/countries/{code}")
async def get_country(code: str, user: dict = Depends(get_current_user)):
    c = await db.countries.find_one({"code": code.upper()}, {"_id": 0})
    if not c:
        raise HTTPException(404, "Country not found")
    unis = await db.universities.find({"country_code": code.upper()}, {"_id": 0}).to_list(200)
    return {"country": c, "universities": unis}


@router.get("/kb/universities")
async def list_universities(
    country: Optional[str] = None,
    search: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    q = {}
    if country:
        q["country_code"] = country.upper()
    if search:
        q["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"course": {"$regex": search, "$options": "i"}},
        ]
    return await db.universities.find(q, {"_id": 0}).sort("name", 1).to_list(500)


@router.get("/sops")
async def list_sops(
    category: Optional[str] = None,
    stage: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    q = {}
    if category:
        q["category"] = category
    if stage:
        q["stage"] = stage
    return await db.sops.find(q, {"_id": 0}).sort("title", 1).to_list(200)


@router.get("/sops/{sop_id}")
async def get_sop(sop_id: str, user: dict = Depends(get_current_user)):
    s = await db.sops.find_one({"id": sop_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "SOP not found")
    return s
