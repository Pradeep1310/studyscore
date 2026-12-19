"""Auth routes: signup, login, me, forgot/reset password, invite accept."""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import (
    create_token, get_current_user, hash_password, verify_password,
)
from core.config import FRONTEND_ORIGIN
from core.tenancy import now_iso, slugify, unique_slug
from services.email import send_email
from models.auth import (SignupRequest, LoginRequest, AuthResponse,
    ForgotPasswordRequest, ResetPasswordRequest, AcceptInviteRequest)


router = APIRouter(tags=["auth"])


@router.post("/auth/signup", response_model=AuthResponse)
async def signup(req: SignupRequest):
    existing = await db.users.find_one({"email": req.email.lower()})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    tenant_id = str(uuid.uuid4())
    slug = await unique_slug(slugify(req.agency_name))
    tenant = {
        "id": tenant_id,
        "slug": slug,
        "name": req.agency_name,
        "plan": "free",   # canonical Free-tier default; upgrade via /billing/checkout
        "currency": "INR",  # agency reporting currency; changeable in Settings
        "billing": {
            "plan": "free",
            "stripe_customer_id": None,
            "stripe_subscription_id": None,
            "subscription_status": None,
            "current_period_end": None,
        },
        "created_at": now_iso(),
    }
    await db.tenants.insert_one(tenant)

    user_id = str(uuid.uuid4())
    user_doc = {
        "id": user_id,
        "tenant_id": tenant_id,
        "email": req.email.lower(),
        "full_name": req.full_name,
        "role": "agency_owner",
        "password_hash": hash_password(req.password),
        "created_at": now_iso(),
    }
    await db.users.insert_one(user_doc)

    token = create_token(user_id, tenant_id, "agency_owner")
    user_doc.pop("password_hash")
    user_doc.pop("_id", None)
    return AuthResponse(token=token, user=user_doc)


@router.post("/auth/login", response_model=AuthResponse)
async def login(req: LoginRequest):
    user = await db.users.find_one({"email": req.email.lower()})
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.get("is_active") is False:
        raise HTTPException(status_code=403, detail="Account deactivated or invite pending")
    token = create_token(user["id"], user.get("tenant_id"), user["role"])
    user.pop("password_hash", None)
    user.pop("_id", None)
    return AuthResponse(token=token, user=user)


@router.get("/auth/me")
async def me(user: dict = Depends(get_current_user)):
    tenant = None
    if user.get("tenant_id"):
        tenant = await db.tenants.find_one({"id": user["tenant_id"]}, {"_id": 0})
    return {"user": user, "tenant": tenant}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _mint_token(collection, user_id: str, hours: int) -> str:
    token = secrets.token_urlsafe(32)
    await collection.insert_one({
        "id": str(uuid.uuid4()), "user_id": user_id,
        "token_hash": _hash_token(token), "used": False,
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(),
        "created_at": now_iso()})
    return token


async def _consume_token(collection, token: str):
    doc = await collection.find_one({"token_hash": _hash_token(token), "used": False})
    if not doc or doc["expires_at"] < now_iso():
        raise HTTPException(400, "Invalid or expired token")
    await collection.update_one({"id": doc["id"]}, {"$set": {"used": True}})
    return doc


@router.post("/auth/forgot-password")
async def forgot_password(req: ForgotPasswordRequest):
    """Always generic response — no account enumeration."""
    user = await db.users.find_one({"email": req.email.lower()})
    if user and user.get("is_active") is not False:
        token = await _mint_token(db.password_resets, user["id"], hours=1)
        send_email(user["email"], "Reset your EnrolPulse password",
                   f"Reset link (valid 1 hour): {FRONTEND_ORIGIN}/reset-password?token={token}\n"
                   "If you did not request this, ignore this email.")
    return {"ok": True, "message": "If that email is registered, a reset link has been sent."}


@router.post("/auth/reset-password")
async def reset_password(req: ResetPasswordRequest):
    if len(req.new_password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    doc = await _consume_token(db.password_resets, req.token)
    await db.users.update_one({"id": doc["user_id"]},
        {"$set": {"password_hash": hash_password(req.new_password)}})
    return {"ok": True}


@router.post("/auth/accept-invite")
async def accept_invite(req: AcceptInviteRequest):
    if len(req.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    doc = await _consume_token(db.invites, req.token)
    await db.users.update_one({"id": doc["user_id"]},
        {"$set": {"password_hash": hash_password(req.password), "is_active": True,
                  "invite_pending": False}})
    return {"ok": True}
