"""OTP-based login + phone-linking flow (WhatsApp / SMS via Twilio)."""
from fastapi import APIRouter, Depends, HTTPException

from core.config import ENABLE_DEV_OTP_PEEK
from core.db import db
from core.security import create_token, get_current_user
from core.tenancy import now_iso
from models.auth import (
    AuthResponse,
    SendOTPRequest, VerifyOTPRequest,
    LinkPhoneSendRequest, LinkPhoneConfirmRequest,
)
from services.otp import (
    normalise_phone, create_otp_record, rate_limit_otp,
    send_otp_via_twilio, verify_otp_code,
)


router = APIRouter(tags=["auth"])


# --- Login via OTP (public) -----------------------------------------

@router.post("/auth/otp/send")
async def auth_otp_send(req: SendOTPRequest):
    phone = normalise_phone(req.phone)
    if not phone or len(phone) < 8:
        raise HTTPException(400, "Invalid phone number")
    if not await rate_limit_otp(phone):
        raise HTTPException(429, "Too many OTP requests. Try again in 15 minutes.")

    code = await create_otp_record(phone, req.channel)
    ok, info = await send_otp_via_twilio(phone, code, req.channel)
    if not ok:
        await db.otp_codes.update_many(
            {"phone": phone, "used": False},
            {"$set": {"used": True, "invalidated_at": now_iso()}},
        )
        if ENABLE_DEV_OTP_PEEK:
            code = await create_otp_record(phone, req.channel)
            return {
                "sent": False, "channel": req.channel, "phone": phone,
                "provider_error": info, "dev_code": code, "dev_mode": True,
            }
        raise HTTPException(502, f"Could not send OTP via {req.channel}: {info}")
    resp = {"sent": True, "channel": req.channel, "phone": phone}
    if ENABLE_DEV_OTP_PEEK:
        resp["dev_code"] = code
        resp["dev_mode"] = True
    return resp


@router.post("/auth/otp/verify", response_model=AuthResponse)
async def auth_otp_verify(req: VerifyOTPRequest):
    phone = normalise_phone(req.phone)
    if not phone:
        raise HTTPException(400, "Invalid phone number")

    ok, msg = await verify_otp_code(phone, req.code)
    if not ok:
        raise HTTPException(401, msg)

    user = await db.users.find_one({"phone": phone})
    if not user:
        raise HTTPException(
            404,
            "Phone verified, but no account is linked. Please log in with email and link your phone from your profile.",
        )

    token = create_token(user["id"], user.get("tenant_id"), user["role"])
    user.pop("password_hash", None)
    user.pop("_id", None)
    return AuthResponse(token=token, user=user)


# --- Link phone to an existing account (authenticated) --------------

@router.post("/auth/phone/link/send")
async def auth_phone_link_send(req: LinkPhoneSendRequest, user: dict = Depends(get_current_user)):
    phone = normalise_phone(req.phone)
    if not phone or len(phone) < 8:
        raise HTTPException(400, "Invalid phone number")

    existing = await db.users.find_one({"phone": phone, "id": {"$ne": user["id"]}})
    if existing:
        raise HTTPException(409, "This phone is already linked to another account.")

    if not await rate_limit_otp(phone):
        raise HTTPException(429, "Too many OTP requests. Try again in 15 minutes.")

    code = await create_otp_record(phone, req.channel)
    ok, info = await send_otp_via_twilio(phone, code, req.channel)
    if not ok:
        await db.otp_codes.update_many(
            {"phone": phone, "used": False},
            {"$set": {"used": True, "invalidated_at": now_iso()}},
        )
        if ENABLE_DEV_OTP_PEEK:
            code = await create_otp_record(phone, req.channel)
            return {
                "sent": False, "channel": req.channel, "phone": phone,
                "provider_error": info, "dev_code": code, "dev_mode": True,
            }
        raise HTTPException(502, f"Could not send OTP via {req.channel}: {info}")
    resp = {"sent": True, "channel": req.channel, "phone": phone}
    if ENABLE_DEV_OTP_PEEK:
        resp["dev_code"] = code
        resp["dev_mode"] = True
    return resp


@router.post("/auth/phone/link/confirm")
async def auth_phone_link_confirm(req: LinkPhoneConfirmRequest, user: dict = Depends(get_current_user)):
    phone = normalise_phone(req.phone)
    if not phone:
        raise HTTPException(400, "Invalid phone number")

    ok, msg = await verify_otp_code(phone, req.code)
    if not ok:
        raise HTTPException(401, msg)

    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {"phone": phone, "phone_verified_at": now_iso()}},
    )
    updated = await db.users.find_one({"id": user["id"]}, {"_id": 0, "password_hash": 0})
    return {"linked": True, "user": updated}
