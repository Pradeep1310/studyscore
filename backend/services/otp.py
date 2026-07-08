"""OTP mint / verify / send. WhatsApp + SMS via Twilio.

Used by /auth/otp/* (login) and /auth/phone/link/* (linking a phone to
an existing account).
"""
import re as _re
import secrets as _secrets
import uuid
from datetime import datetime, timezone, timedelta

from twilio.rest import Client as TwilioClient
from twilio.base.exceptions import TwilioRestException

from core.config import TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM, TWILIO_SMS_FROM
from core.db import db
from core.logger import logger
from core.security import hash_password, verify_password
from core.tenancy import now_iso


def normalise_phone(raw: str) -> str:
    """Normalise to +<digits> form. Empty/None -> ''."""
    if not raw:
        return ""
    s = raw.strip()
    digits = _re.sub(r"\D", "", s)
    if not digits:
        return ""
    return f"+{digits}"


async def send_otp_via_twilio(phone: str, code: str, channel: str) -> tuple[bool, str]:
    """Returns (success, error_or_status). Does not raise."""
    if not (TWILIO_SID and TWILIO_TOKEN):
        return False, "Twilio not configured"

    if channel == "whatsapp":
        if not TWILIO_FROM:
            return False, "TWILIO_WHATSAPP_FROM not configured"
        to_number = f"whatsapp:{phone}"
        from_number = TWILIO_FROM
    elif channel == "sms":
        if not TWILIO_SMS_FROM:
            return False, "TWILIO_SMS_FROM not configured. Add an SMS-enabled Twilio number to backend/.env."
        to_number = phone
        from_number = TWILIO_SMS_FROM
    else:
        return False, f"Unknown channel: {channel}"

    body = f"Your Enrol verification code is: {code}\n\nValid for 5 minutes. Do not share."
    try:
        client = TwilioClient(TWILIO_SID, TWILIO_TOKEN)
        msg = client.messages.create(from_=from_number, to=to_number, body=body)
        return True, msg.sid
    except TwilioRestException as e:
        logger.exception(f"Twilio {channel} OTP send failed")
        return False, e.msg
    except Exception as e:
        logger.exception(f"Generic {channel} OTP send failed")
        return False, str(e)


async def create_otp_record(phone: str, channel: str) -> str:
    """Generates a 6-digit code, stores bcrypt hash + metadata, returns plaintext code."""
    code = f"{_secrets.randbelow(1_000_000):06d}"
    code_hash = hash_password(code)
    # Invalidate prior unused codes for this phone
    await db.otp_codes.update_many(
        {"phone": phone, "used": False},
        {"$set": {"used": True, "invalidated_at": now_iso()}},
    )
    await db.otp_codes.insert_one({
        "id": str(uuid.uuid4()),
        "phone": phone,
        "code_hash": code_hash,
        "channel": channel,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        "attempts": 0,
        "used": False,
        "created_at": now_iso(),
    })
    return code


async def rate_limit_otp(phone: str) -> bool:
    """True if allowed to send, False if rate-limited (3 OTPs / 15 min)."""
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
    recent = await db.otp_codes.count_documents({"phone": phone, "created_at": {"$gte": cutoff}})
    return recent < 3


async def verify_otp_code(phone: str, code: str) -> tuple[bool, str]:
    """Returns (ok, message)."""
    record = await db.otp_codes.find_one(
        {"phone": phone, "used": False},
        sort=[("created_at", -1)],
    )
    if not record:
        return False, "No active code. Please request a new OTP."
    if record["attempts"] >= 5:
        await db.otp_codes.update_one({"id": record["id"]}, {"$set": {"used": True}})
        return False, "Too many attempts. Request a new OTP."
    if record["expires_at"] < now_iso():
        await db.otp_codes.update_one({"id": record["id"]}, {"$set": {"used": True}})
        return False, "Code expired. Request a new OTP."
    if not verify_password(code, record["code_hash"]):
        await db.otp_codes.update_one({"id": record["id"]}, {"$inc": {"attempts": 1}})
        return False, "Incorrect code."
    await db.otp_codes.update_one({"id": record["id"]}, {"$set": {"used": True, "verified_at": now_iso()}})
    return True, "ok"
