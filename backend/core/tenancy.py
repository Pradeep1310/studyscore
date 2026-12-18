"""Tenancy filters, slug helpers, audit-log writer, ISO timestamp.

Kept in one file because they're all cross-cutting utilities that most
route modules import at least one of.
"""
import re as _re
import uuid
from datetime import datetime, timezone
from typing import Optional

from .db import db
from .logger import logger


# ---------- Time -----------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- Tenant filters ------------------------------------------

# Sprint 3 (flagged for Pradeep approval): super_admin is metadata-only.
# An impossible tenant scope means student/commercial queries return
# nothing (404/empty), while /admin agency+KPI endpoints (which do not use
# this filter) keep working. Revert = return {} here again.
SUPER_ADMIN_SCOPE = "__super_admin_metadata_only__"

def tenant_filter(user: dict) -> dict:
    """Base tenant scope. Super admin: metadata-only, no tenant records."""
    if user["role"] == "super_admin":
        return {"tenant_id": SUPER_ADMIN_SCOPE}
    return {"tenant_id": user["tenant_id"]}


def student_query_filter(user: dict) -> dict:
    """Tenant filter + strict counsellor scoping.

    Counsellors may only see/mutate students where `assigned_to == user["id"]`.
    Managers, agency_owners and staff see everything in their tenant.
    Super admins see no student records (metadata-only).
    """
    q = tenant_filter(user)
    if user["role"] == "counsellor":
        q["assigned_to"] = user["id"]
    return q


# ---------- Slug generation -----------------------------------------
# Kebab-case ASCII of a tenant name, digit-suffixed on collision.

_SLUG_RX = _re.compile(r"[^a-z0-9]+")


def slugify(name: str) -> str:
    s = _SLUG_RX.sub("-", (name or "").lower()).strip("-")
    return s or "agency"


async def unique_slug(base: str) -> str:
    """Return a slug not already used by any tenant. Suffix -2/-3/… on collision."""
    slug = base
    n = 2
    while await db.tenants.find_one({"slug": slug}, {"_id": 1}):
        slug = f"{base}-{n}"
        n += 1
    return slug


# ---------- Audit log ------------------------------------------------

async def log_activity(
    tenant_id: Optional[str],
    actor: Optional[dict],
    action: str,
    target_type: str,
    target_id: Optional[str] = None,
    target_name: Optional[str] = None,
    meta: Optional[dict] = None,
) -> None:
    """Append a durable, tenant-scoped audit record.

    Best-effort: never raises. Callers pass their existing user dict as actor.
    For system-initiated actions (public webhook, worker), actor may be None.
    """
    try:
        await db.activity_logs.insert_one({
            "id": str(uuid.uuid4()),
            "tenant_id": tenant_id,
            "at": now_iso(),
            "actor_user_id": (actor or {}).get("id"),
            "actor_name": (actor or {}).get("full_name") or "System",
            "actor_role": (actor or {}).get("role"),
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "target_name": target_name,
            "meta": meta or {},
        })
    except Exception:
        logger.exception("log_activity failed (non-fatal)")
