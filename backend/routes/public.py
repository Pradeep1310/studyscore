"""Public webhook — unauthenticated lead capture + embed snippet endpoint."""
import os
import uuid
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.logger import logger
from core.security import require_roles
from core.tenancy import now_iso
from models.public import PublicLeadRequest
from services.dedup import find_duplicate_student
from services.routing import route_one


router = APIRouter(tags=["public"])


@router.post("/public/leads/{tenant_slug}")
async def public_lead_intake(tenant_slug: str, req: PublicLeadRequest):
    """Unauthenticated lead intake for agency websites.

    Anti-abuse:
      - Honeypot field `website` — if populated, silently return 200.
      - Rolling rate limit: 60 successful leads / hour / tenant slug.
      - `full_name` required and non-empty; anything else optional.
    """
    if req.website:
        return {"ok": True, "id": None}

    if not (req.full_name or "").strip():
        raise HTTPException(400, "full_name is required")

    tenant = await db.tenants.find_one({"slug": tenant_slug}, {"_id": 0, "id": 1, "name": 1})
    if not tenant:
        raise HTTPException(404, "Unknown tenant")
    tenant_id = tenant["id"]

    cutoff = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    # Rate-limit key is server-owned (intake_channel), never caller source.
    recent = await db.students.count_documents({
        "tenant_id": tenant_id,
        "$or": [{"intake_channel": "public_webhook"}, {"source": "website"}],
        "created_at": {"$gte": cutoff},
    })
    if recent >= 60:
        raise HTTPException(429, "Rate limit exceeded. Please try again later.")

    # Deduplication — public form resubmissions ACK 200 with existing id.
    existing_dup = await find_duplicate_student(tenant_id, req.email, req.phone)
    if existing_dup:
        await db.students.update_one(
            {"id": existing_dup["id"]},
            {"$set": {"updated_at": now_iso()},
             "$push": {"timeline": {
                 "at": now_iso(),
                 "by": "Public webhook",
                 "event": "Duplicate lead submission via website (existing record retained)",
             }}},
        )
        logger.info("public lead duplicate tenant=%s", tenant_id)
        # Generic ACK: do not leak existence or the existing record id.
        return {"ok": True, "message": "Thanks — we'll be in touch shortly."}

    target = await route_one(tenant_id, req.country_interest or "")

    student_id = str(uuid.uuid4())
    doc = {
        "id": student_id,
        "tenant_id": tenant_id,
        "full_name": req.full_name.strip(),
        "email": (req.email or "").strip().lower() or None,
        "phone": (req.phone or "").strip() or None,
        "country_interest": (req.country_interest or "").strip() or None,
        "course_interest": (req.course_interest or "").strip() or None,
        "budget_usd": req.budget_usd,
        "segment": "hot",
        "stage": "inquiry",
        "notes": (req.notes or "").strip() or None,
        "source": req.source or "website",
        "intake_channel": "public_webhook",
        "assigned_to": target["id"] if target else None,
        "assigned_to_name": target["full_name"] if target else None,
        "created_by": None,
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "marketing_consent": {
            "granted": req.marketing_consent is True,
            "granted_at": now_iso() if req.marketing_consent is True else None,
            "source": "public_webhook",
            "version": req.consent_version or "unspecified",
            "recorded_at": now_iso(),
        },
        "timeline": [{
            "at": now_iso(),
            "by": "Public webhook",
            "event": (
                f"Lead captured via website{' → auto-routed to ' + target['full_name'] if target else ' (unassigned)'}"
            ),
        }],
    }
    await db.students.insert_one(doc)
    logger.info("public lead intake tenant=%s student=%s routed=%s", tenant_id, student_id, bool(target))
    return {"ok": True, "id": student_id, "message": "Thanks — we'll be in touch shortly."}


@router.get("/integrations/webhook-embed")
async def webhook_embed_snippet(user: dict = Depends(require_roles("agency_owner", "manager"))):
    """Return the copy-paste snippet for the tenant's public webhook."""
    tenant = await db.tenants.find_one({"id": user["tenant_id"]}, {"_id": 0, "slug": 1, "name": 1})
    if not tenant or not tenant.get("slug"):
        raise HTTPException(500, "Tenant slug not provisioned. Contact platform admin.")
    slug = tenant["slug"]
    backend = os.environ.get("PUBLIC_BACKEND_URL") or os.environ.get("FRONTEND_ORIGIN", "")
    endpoint = f"{backend.rstrip('/')}/api/public/leads/{slug}"
    return {
        "endpoint": endpoint,
        "slug": slug,
        "example_curl": (
            f"curl -X POST '{endpoint}' \\\n"
            f"  -H 'Content-Type: application/json' \\\n"
            f"  -d '{{\"full_name\":\"Aisha Khan\",\"email\":\"a@example.com\",\"country_interest\":\"Canada\"}}'"
        ),
    }
