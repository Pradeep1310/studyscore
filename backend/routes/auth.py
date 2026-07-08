"""Auth routes: signup, login, me."""
import uuid

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import (
    create_token, get_current_user, hash_password, verify_password,
)
from core.tenancy import now_iso, slugify, unique_slug
from models.auth import SignupRequest, LoginRequest, AuthResponse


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
