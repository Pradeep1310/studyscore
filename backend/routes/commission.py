"""Commission Case Platform: partners, rate cards, cases, claims.

Partners (Section 1, this build): the payer entities that actually owe the
agency money. Every commission case references exactly one payer_partner_id,
even for direct university relationships (type=institution_direct), so
aging, escalation, and risk flagging always attach to a single entity,
never a bare university-name string.
"""

import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import get_current_user, require_roles
from core.tenancy import now_iso
from models.commission import PartnerCreate, PartnerUpdate, PartnerRiskFlagRequest

router = APIRouter(tags=["commission"])

_WHITESPACE_RX = re.compile(r"\s+")


def _normalize_name(name: str) -> str:
    return _WHITESPACE_RX.sub(" ", (name or "").strip().lower())


@router.get("/commission/partners")
async def list_partners(
    type: Optional[str] = None,
    status: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    q = {"tenant_id": user["tenant_id"]}

    if type:
        q["type"] = type

    if status:
        q["status"] = status

    partners = await db.partners.find(q, {"_id": 0}).sort("name", 1).to_list(500)
    return partners


@router.post("/commission/partners")
async def create_partner(
    payload: PartnerCreate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    name_normalized = _normalize_name(payload.name)

    existing = await db.partners.find_one(
        {
            "tenant_id": user["tenant_id"],
            "name_normalized": name_normalized,
        }
    )

    if existing:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "duplicate_partner",
                "message": f"A partner named '{existing['name']}' already exists.",
                "existing": existing,
            },
        )

    doc = {
        "id": str(uuid.uuid4()),
        "tenant_id": user["tenant_id"],
        "name": payload.name.strip(),
        "name_normalized": name_normalized,
        "type": payload.type,
        "university_ref": (
            payload.university_ref
            if payload.type == "institution_direct"
            else None
        ),
        "contacts": [c.model_dump() for c in payload.contacts],
        "default_payment_terms": payload.default_payment_terms.model_dump(),
        "status": payload.status,
        "risk_flag": {"flagged": False, "reason": None, "flagged_at": None},
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "created_by": user["id"],
    }

    await db.partners.insert_one(doc)
    doc.pop("_id", None)
    return doc


@router.get("/commission/partners/{partner_id}")
async def get_partner(
    partner_id: str,
    user: dict = Depends(get_current_user),
):
    p = await db.partners.find_one(
        {"id": partner_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not p:
        raise HTTPException(404, "Partner not found")

    return p


@router.put("/commission/partners/{partner_id}")
async def update_partner(
    partner_id: str,
    payload: PartnerUpdate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": partner_id, "tenant_id": user["tenant_id"]}

    existing = await db.partners.find_one(q, {"_id": 0})

    if not existing:
        raise HTTPException(404, "Partner not found")

    updates = {
        k: v
        for k, v in payload.model_dump(exclude_unset=True).items()
        if v is not None
    }

    if "name" in updates:
        new_normalized = _normalize_name(updates["name"])

        clash = await db.partners.find_one(
            {
                "tenant_id": user["tenant_id"],
                "name_normalized": new_normalized,
                "id": {"$ne": partner_id},
            }
        )

        if clash:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "duplicate_partner",
                    "message": f"A partner named '{clash['name']}' already exists.",
                },
            )

        updates["name"] = updates["name"].strip()
        updates["name_normalized"] = new_normalized

    if "contacts" in updates:
        updates["contacts"] = [
            c if isinstance(c, dict) else c.model_dump()
            for c in updates["contacts"]
        ]

    if "default_payment_terms" in updates:
        v = updates["default_payment_terms"]
        updates["default_payment_terms"] = v if isinstance(v, dict) else v.model_dump()

    updates["updated_at"] = now_iso()

    await db.partners.update_one(q, {"$set": updates})

    return await db.partners.find_one(q, {"_id": 0})


@router.put("/commission/partners/{partner_id}/risk-flag")
async def set_partner_risk_flag(
    partner_id: str,
    payload: PartnerRiskFlagRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": partner_id, "tenant_id": user["tenant_id"]}

    existing = await db.partners.find_one(q, {"_id": 0})

    if not existing:
        raise HTTPException(404, "Partner not found")

    await db.partners.update_one(
        q,
        {
            "$set": {
                "risk_flag": {
                    "flagged": payload.flagged,
                    "reason": payload.reason,
                    "flagged_at": now_iso() if payload.flagged else None,
                },
                "updated_at": now_iso(),
            }
        },
    )

    return await db.partners.find_one(q, {"_id": 0})


from models.commission import RateCardCreate, RateCardUpdate  # noqa: E402


@router.get("/commission/rate-cards")
async def list_rate_cards(
    partner_id: Optional[str] = None,
    university_id: Optional[str] = None,
    program_level: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    q = {"tenant_id": user["tenant_id"]}

    if partner_id is not None:
        q["partner_id"] = partner_id

    if university_id:
        q["university_id"] = university_id

    if program_level:
        q["program_level"] = program_level

    cards = await db.rate_cards.find(q, {"_id": 0}).sort("effective_from", -1).to_list(1000)
    return cards


