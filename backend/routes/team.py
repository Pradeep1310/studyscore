"""Team management — invite counsellors, list team members."""
import uuid
from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import get_current_user, hash_password, require_roles
from core.tenancy import now_iso
from models.team import CreateUserRequest, InviteUserRequest
from core.config import FRONTEND_ORIGIN
from routes.auth import _mint_token
from services.email import send_email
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


@router.post("/team/invite")
async def invite_team_user(req: InviteUserRequest,
                           user: dict = Depends(require_roles("agency_owner", "manager"))):
    cap_err = await enforce_counsellors_cap(user["tenant_id"])
    if cap_err:
        raise HTTPException(status_code=402, detail=cap_err)
    if await db.users.find_one({"email": req.email.lower()}):
        raise HTTPException(400, "Email already registered")
    new_id = str(uuid.uuid4())
    doc = {"id": new_id, "tenant_id": user["tenant_id"], "email": req.email.lower(),
           "full_name": req.full_name, "role": req.role, "is_active": False,
           "password_hash": hash_password(uuid.uuid4().hex),  # unusable until invite accepted
           "created_at": now_iso(), "created_by": user["id"]}
    await db.users.insert_one(doc)
    token = await _mint_token(db.invites, new_id, hours=72)
    send_email(doc["email"], "You are invited to EnrolPulse",
               f"Accept your invite (valid 72 hours): {FRONTEND_ORIGIN}/accept-invite?token={token}")
    doc.pop("password_hash"); doc.pop("_id", None)
    return doc


@router.post("/team/users/{user_id}/deactivate")
async def deactivate_user(user_id: str,
                          user: dict = Depends(require_roles("agency_owner", "manager"))):
    return await _set_active(user_id, False, user)


@router.post("/team/users/{user_id}/reactivate")
async def reactivate_user(user_id: str,
                          user: dict = Depends(require_roles("agency_owner", "manager"))):
    return await _set_active(user_id, True, user)


async def _set_active(user_id, active, actor):
    if user_id == actor["id"]:
        raise HTTPException(400, "Cannot deactivate yourself")
    target = await db.users.find_one(
        {"id": user_id, "tenant_id": actor["tenant_id"]}, {"_id": 0, "password_hash": 0})
    if not target:
        raise HTTPException(404, "User not found")
    if target["role"] == "agency_owner" and actor["role"] != "agency_owner":
        raise HTTPException(403, "Only an owner can change an owner account")
    await db.users.update_one({"id": user_id}, {"$set": {"is_active": active}})
    target["is_active"] = active
    return target
