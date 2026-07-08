"""Billing service — Stripe client wrapper, plan helpers, cap enforcement.

Note: FastAPI dependencies MUST NOT live here — keep this file HTTP-free
so the same helpers can be reused from workers, migrations, tests.
"""
import os
from datetime import datetime, timezone
from typing import Optional

import stripe

from core.db import db
from core.tenancy import now_iso
from models.billing import (
    PLAN_FREE, PLAN_PRO, PLAN_SCALE,
    LOOKUP_PRO_MONTHLY, LOOKUP_SCALE_MONTHLY, LOOKUP_TO_PLAN,
    PLAN_LIMITS,
)

stripe.api_key = os.environ.get("STRIPE_SECRET_KEY") or "sk_test_emergent"


# ---------- Tenant plan resolution ----------------------------------

async def get_tenant_plan(tenant_id: str) -> str:
    """Return the canonical plan tag for a tenant. Defaults to 'free'
    for tenants provisioned before billing existed."""
    if not tenant_id:
        return PLAN_FREE
    t = await db.tenants.find_one({"id": tenant_id}, {"_id": 0, "plan": 1})
    return (t or {}).get("plan") or PLAN_FREE


async def get_billing_state(tenant_id: str) -> dict:
    """Return the persisted billing sub-doc + current plan for /billing UI."""
    t = await db.tenants.find_one(
        {"id": tenant_id}, {"_id": 0, "plan": 1, "billing": 1},
    )
    if not t:
        return {"plan": PLAN_FREE, "billing": {}}
    return {
        "plan": t.get("plan") or PLAN_FREE,
        "billing": t.get("billing") or {},
    }


def plan_limit(plan: str, key: str) -> int:
    return PLAN_LIMITS.get(plan, PLAN_LIMITS[PLAN_FREE]).get(key, 0)


# ---------- Cap enforcement -----------------------------------------

async def enforce_students_cap(tenant_id: str) -> Optional[dict]:
    """Return None if under cap; else return a 402-shape error payload
    the caller can raise as HTTPException(402, detail=...).
    """
    plan = await get_tenant_plan(tenant_id)
    limit = plan_limit(plan, "students")
    if limit >= 10**8:  # effectively unlimited
        return None
    current = await db.students.count_documents({"tenant_id": tenant_id})
    if current >= limit:
        return {
            "code": "plan_cap_reached",
            "resource": "students",
            "plan": plan,
            "current": current,
            "limit": limit,
            "message": (
                f"Your {plan.title()} plan is capped at {limit} students. "
                f"Upgrade to Pro or Scale to add more."
            ),
        }
    return None


async def enforce_counsellors_cap(tenant_id: str) -> Optional[dict]:
    plan = await get_tenant_plan(tenant_id)
    limit = plan_limit(plan, "counsellors")
    if limit >= 10**8:
        return None
    current = await db.users.count_documents({
        "tenant_id": tenant_id,
        "role": {"$in": ["counsellor", "manager", "staff"]},
    })
    if current >= limit:
        return {
            "code": "plan_cap_reached",
            "resource": "counsellors",
            "plan": plan,
            "current": current,
            "limit": limit,
            "message": (
                f"Your {plan.title()} plan is capped at {limit} team members. "
                f"Upgrade to add more counsellors."
            ),
        }
    return None


# ---------- Stripe wrappers -----------------------------------------

def find_price_id(lookup_key: str) -> Optional[str]:
    """Resolve a stable lookup_key to the current live price id.

    Prices are created via scripts/setup_stripe.py — the lookup_key is
    stable across amount changes; app code never hardcodes a price_ id.
    """
    prices = stripe.Price.list(lookup_keys=[lookup_key], active=True, limit=1).data
    return prices[0].id if prices else None


async def upsert_tenant_billing(
    tenant_id: str,
    *,
    plan: Optional[str] = None,
    stripe_customer_id: Optional[str] = None,
    stripe_subscription_id: Optional[str] = None,
    subscription_status: Optional[str] = None,
    current_period_end: Optional[int] = None,
    last_checkout_session_id: Optional[str] = None,
) -> None:
    """Merge-write into tenants.billing.* and (optionally) tenants.plan."""
    now = now_iso()
    set_map: dict = {"billing.updated_at": now}
    if plan is not None:
        set_map["plan"] = plan
        set_map["billing.plan"] = plan
    if stripe_customer_id is not None:
        set_map["billing.stripe_customer_id"] = stripe_customer_id
    if stripe_subscription_id is not None:
        set_map["billing.stripe_subscription_id"] = stripe_subscription_id
    if subscription_status is not None:
        set_map["billing.subscription_status"] = subscription_status
    if current_period_end is not None:
        set_map["billing.current_period_end"] = datetime.fromtimestamp(
            current_period_end, tz=timezone.utc,
        ).isoformat()
    if last_checkout_session_id is not None:
        set_map["billing.last_checkout_session_id"] = last_checkout_session_id
    await db.tenants.update_one({"id": tenant_id}, {"$set": set_map})


def plan_from_subscription(sub: dict) -> Optional[str]:
    """Given a Stripe Subscription object, resolve it back to our plan tag."""
    items = (sub.get("items") or {}).get("data") or []
    for item in items:
        price = item.get("price") or {}
        lk = price.get("lookup_key")
        if lk in LOOKUP_TO_PLAN:
            return LOOKUP_TO_PLAN[lk]
    return None
