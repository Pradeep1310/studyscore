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


async def _issue_invite(doc: dict) -> bool:
    """Mint a fresh 72h invite token and email the accept link.

    Any earlier unused invite tokens for this user are invalidated first,
    so only the newest link works. Returns True only if the email provider
    accepted the message; the caller surfaces False honestly instead of
    reporting a silent success.
    """
    await db.invites.update_many(
        {"user_id": doc["id"], "used": False}, {"$set": {"used": True}})
    token = await _mint_token(db.invites, doc["id"], hours=72)
    sent = send_email(
        doc["email"], "You are invited to EnrolPulse",
        "You have been invited to join your agency on EnrolPulse. "
        "If you were not expecting this invite, ignore this email.\n\n"
        f"Accept your invite and set your password (valid 72 hours): "
        f"{FRONTEND_ORIGIN}/accept-invite?token={token}")
    await db.users.update_one(
        {"id": doc["id"]},
        {"$set": {"invite_email_sent": bool(sent), "invited_at": now_iso()}})
    doc["invite_email_sent"] = bool(sent)
    return bool(sent)


def _invite_response(doc: dict, sent: bool) -> dict:
    out = {k: v for k, v in doc.items() if k not in ("password_hash", "_id")}
    out["invite_email_sent"] = sent
    if not sent:
        out["warning"] = (
            "Invite created, but the invite email could not be sent. "
            "Use Resend invite from the Team page to try again.")
    return out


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
           "invite_pending": True,
           "password_hash": hash_password(uuid.uuid4().hex),  # unusable until invite accepted
           "created_at": now_iso(), "created_by": user["id"]}
    await db.users.insert_one(doc)
    # If sending fails the pending user is kept (not silently lost): the
    # response carries invite_email_sent=False + a warning, and the Team
    # page offers Resend invite for pending users.
    sent = await _issue_invite(doc)
    return _invite_response(doc, sent)


@router.post("/team/users/{user_id}/resend-invite")
async def resend_invite(user_id: str,
                        user: dict = Depends(require_roles("agency_owner", "manager"))):
    target = await db.users.find_one(
        {"id": user_id, "tenant_id": user["tenant_id"]},
        {"_id": 0, "password_hash": 0})
    if not target:
        raise HTTPException(404, "User not found")
    if not target.get("invite_pending") or target.get("is_active") is not False:
        raise HTTPException(400, "No pending invite for this user")
    sent = await _issue_invite(target)
    return _invite_response(target, sent)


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
