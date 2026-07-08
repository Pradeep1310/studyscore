"""Team management — invite counsellors, list team members."""
import uuid
from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import get_current_user, hash_password, require_roles
from core.tenancy import now_iso
from models.team import CreateUserRequest
from services.billing import enforce_counsellors_cap


router = APIRouter(tags=["team"])


@router.post("/team/users")
async def create_team_user(
    req: CreateUserRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    cap_err = await enforce_counsellors_cap(user["tenant_id"])
    if cap_err:
        raise HTTPException(status_code=402, detail=cap_err)
    if await db.users.find_one({"email": req.email.lower()}):
        raise HTTPException(400, "Email already registered")
    new_id = str(uuid.uuid4())
    doc = {
        "id": new_id,
        "tenant_id": user["tenant_id"],
        "email": req.email.lower(),
        "full_name": req.full_name,
        "role": req.role,
        "password_hash": hash_password(req.password),
        "created_at": now_iso(),
        "created_by": user["id"],
    }
    await db.users.insert_one(doc)
    doc.pop("password_hash")
    doc.pop("_id", None)
    return doc


@router.get("/team/users")
async def list_team_users(user: dict = Depends(get_current_user)):
    if user["role"] == "super_admin":
        return []
    users = await db.users.find(
        {"tenant_id": user["tenant_id"]},
        {"_id": 0, "password_hash": 0},
    ).to_list(200)
    return users
