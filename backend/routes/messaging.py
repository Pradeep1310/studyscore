"""Outbound WhatsApp (Twilio) + Email (SendGrid) + inbound Twilio webhook."""
import re as _re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response as FastResponse
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
from twilio.rest import Client as TwilioClient
from twilio.base.exceptions import TwilioRestException

from core.config import (
    TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM,
    SENDGRID_KEY, SENDGRID_FROM, ALLOW_UNSIGNED_TWILIO_WEBHOOK,
)
from core.db import db
from core.logger import logger
from core.security import get_current_user
from core.tenancy import now_iso, student_query_filter
from models.messaging import SendWhatsAppRequest, SendEmailRequest


router = APIRouter(tags=["messaging"])


# --- Outbound WhatsApp -----------------------------------------------

@router.post("/students/{student_id}/whatsapp")
async def send_whatsapp(student_id: str, req: SendWhatsAppRequest, user: dict = Depends(get_current_user)):
    q = {"id": student_id, **student_query_filter(user)}
    student = await db.students.find_one(q, {"_id": 0})
    if not student:
        raise HTTPException(404, "Student not found")
    if not student.get("phone"):
        raise HTTPException(400, "Student has no phone number")
    if not (TWILIO_SID and TWILIO_TOKEN and TWILIO_FROM):
        raise HTTPException(503, "Twilio not configured. Add TWILIO_* in backend/.env")

    raw_phone = student["phone"].replace(" ", "").replace("-", "")
    to_number = raw_phone if raw_phone.startswith("whatsapp:") else f"whatsapp:{raw_phone}"

    try:
        client = TwilioClient(TWILIO_SID, TWILIO_TOKEN)
        msg = client.messages.create(from_=TWILIO_FROM, to=to_number, body=req.message)
        status_val, sid = msg.status, msg.sid
    except TwilioRestException as e:
        logger.exception("Twilio send failed")
        await db.students.update_one({"id": student_id}, {"$push": {"timeline": {
            "at": now_iso(), "by": user["full_name"],
            "event": f"WhatsApp send failed: {e.msg}",
        }}})
        raise HTTPException(502, f"Twilio error: {e.msg}")

    await db.students.update_one(
        {"id": student_id},
        {"$set": {"last_contact_at": now_iso()},
         "$push": {"timeline": {
             "at": now_iso(), "by": user["full_name"],
             "event": f"WhatsApp sent ({status_val})",
             "meta": {"sid": sid, "channel": "whatsapp"},
         }}},
    )
    return {"sid": sid, "status": status_val, "to": to_number}


# --- Outbound Email --------------------------------------------------

@router.post("/students/{student_id}/email")
async def send_email(student_id: str, req: SendEmailRequest, user: dict = Depends(get_current_user)):
    q = {"id": student_id, **student_query_filter(user)}
    student = await db.students.find_one(q, {"_id": 0})
    if not student:
        raise HTTPException(404, "Student not found")
    if not student.get("email"):
        raise HTTPException(400, "Student has no email")

    configured = bool(SENDGRID_KEY and SENDGRID_FROM)

    send_status = "draft_saved"
    error_msg = None
    if configured:
        try:
            sg = SendGridAPIClient(SENDGRID_KEY)
            mail = Mail(
                from_email=SENDGRID_FROM,
                to_emails=student["email"],
                subject=req.subject,
                plain_text_content=req.body,
            )
            resp = sg.send(mail)
            send_status = "sent" if 200 <= resp.status_code < 300 else f"failed_{resp.status_code}"
        except Exception as e:
            logger.exception("sendgrid failed")
            send_status = "failed"
            error_msg = str(e)[:240]

    event_label = {
        "sent": "Email sent",
        "draft_saved": "Email drafted",
        "failed": "Email send failed",
    }.get(send_status, f"Email {send_status}")
    await db.students.update_one(
        {"id": student_id},
        {"$set": {"last_contact_at": now_iso()} if send_status == "sent" else {},
         "$push": {"timeline": {
             "at": now_iso(), "by": user["full_name"],
             "event": event_label,
             "meta": {"subject": req.subject, "configured": configured, "error": error_msg},
         }}},
    )

    if not configured:
        return {
            "status": "not_configured",
            "message": "SendGrid not configured. Add SENDGRID_API_KEY and SENDGRID_FROM_EMAIL in backend/.env to enable sending.",
            "draft_saved": True,
        }
    if send_status == "sent":
        return {"status": "sent", "to": student["email"], "subject": req.subject}
    raise HTTPException(502, f"Email send failed: {error_msg or send_status}")


# --- Inbound Twilio webhook (public) --------------------------------

@router.post("/webhooks/twilio/inbound")
async def twilio_inbound(request: Request):
    """Twilio inbound WhatsApp/SMS. Signature-validated, tenant-safe.

    Fail closed: without TWILIO_AUTH_TOKEN (and no explicit dev opt-out)
    the webhook rejects. A phone matching students in more than one
    tenant is ambiguous (no tenant-number mapping exists yet) and must
    not mutate any tenant's record.
    """
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    From = params.get("From", "")
    Body = params.get("Body", "")
    MessageSid = params.get("MessageSid", "")

    if TWILIO_TOKEN:
        from twilio.request_validator import RequestValidator
        signature = request.headers.get("X-Twilio-Signature", "")
        if not RequestValidator(TWILIO_TOKEN).validate(str(request.url), params, signature):
            raise HTTPException(403, "Invalid Twilio signature")
    elif not ALLOW_UNSIGNED_TWILIO_WEBHOOK:
        raise HTTPException(503, "Twilio webhook not configured")

    raw = From.replace("whatsapp:", "").strip()
    digits = _re.sub(r"\D", "", raw)
    tail = digits[-10:] if len(digits) >= 10 else digits
    matches = []
    if tail:
        matches = await db.students.find(
            {"phone": {"$regex": _re.escape(tail) + "$"}}, {"_id": 0}
        ).to_list(20)
        # Keep only exact last-10 matches (regex alone can over-match).
        matches = [m for m in matches
                   if _re.sub(r"\D", "", m.get("phone") or "")[-10:] == tail]
    tenant_ids = {m.get("tenant_id") for m in matches}
    student = matches[0] if len(matches) == 1 and len(tenant_ids) == 1 else None

    if student:
        await db.students.update_one(
            {"id": student["id"], "tenant_id": student["tenant_id"]},
            {"$set": {"last_contact_at": now_iso()},
             "$push": {"timeline": {
                 "at": now_iso(),
                 "by": student["full_name"],
                 "event": f"WhatsApp REPLY: {Body[:240]}",
                 "meta": {"sid": MessageSid, "channel": "whatsapp_inbound", "from": raw},
             }}},
        )
        logger.info("Inbound WA matched student=%s tenant=%s", student["id"], student["tenant_id"])
    else:
        await db.webhook_unmatched.insert_one({
            "id": str(uuid.uuid4()),
            "channel": "whatsapp",
            "from": raw,
            "body": Body,
            "sid": MessageSid,
            "ambiguous_tenants": len(tenant_ids) if len(tenant_ids) > 1 else 0,
            "received_at": now_iso(),
        })
        logger.warning("Inbound WA unmatched/ambiguous (tenants=%d)", len(tenant_ids))

    return FastResponse(content="<Response></Response>", media_type="application/xml")
