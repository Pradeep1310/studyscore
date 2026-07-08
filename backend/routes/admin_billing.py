"""Super-Admin MRR dashboard — recurring revenue, churn, per-tenant billing.

MRR is computed live from `tenants.billing.*` (which stripe webhooks keep in
sync). A manual "Sync from Stripe" endpoint reconciles every tenant against
Stripe's canonical subscription state — call it after suspected webhook drift.
"""
from datetime import datetime, timezone, timedelta
from typing import Optional

import stripe
from fastapi import APIRouter, Depends, HTTPException, Query

from core.db import db
from core.logger import logger
from core.security import require_roles
from core.tenancy import log_activity, now_iso
from models.billing import (
    PLAN_FREE, PLAN_PRO, PLAN_SCALE, LOOKUP_TO_PLAN,
    PLAN_LIMITS,
)


router = APIRouter(tags=["admin:billing"])


PLAN_PRICE_INR = {PLAN_PRO: 5900, PLAN_SCALE: 19900}
ACTIVE_STATUSES = ("active", "trialing")


# =====================================================================
# GET /admin/billing/mrr   — top-of-dashboard KPIs
# =====================================================================

@router.get("/admin/billing/mrr")
async def mrr_kpis(user: dict = Depends(require_roles("super_admin"))):
    """Aggregate MRR + churn + subscriber counts across all tenants.

    Everything computed from local Mongo — Stripe is authoritative but only
    consulted on the explicit /sync-from-stripe endpoint or via webhooks.
    """
    now = datetime.now(timezone.utc)
    month_ago = (now - timedelta(days=30)).isoformat()

    # Active by plan
    by_plan: dict[str, int] = {}
    for plan in (PLAN_PRO, PLAN_SCALE):
        by_plan[plan] = await db.tenants.count_documents({
            "plan": plan,
            "billing.subscription_status": {"$in": list(ACTIVE_STATUSES)},
        })
    active_total = sum(by_plan.values())

    mrr_by_plan = {p: n * PLAN_PRICE_INR[p] for p, n in by_plan.items()}
    mrr = sum(mrr_by_plan.values())

    # Free tenants — anyone whose subscription isn't active. Cheaper than a
    # multi-clause $or, and we recompute the same thing below.
    total_tenants = await db.tenants.count_documents({})
    free_tenants = max(0, total_tenants - active_total)

    # Churned in last 30 days
    canceled_this_month = await db.tenants.count_documents({
        "billing.subscription_status": "canceled",
        "billing.updated_at": {"$gte": month_ago},
    })

    past_due = await db.tenants.count_documents({
        "billing.subscription_status": "past_due",
    })

    trialing = await db.tenants.count_documents({
        "billing.subscription_status": "trialing",
    })

    # New MRR added this month — from payment_transactions marked paid in last 30d
    paid_txns = await db.payment_transactions.find(
        {"payment_status": "paid", "updated_at": {"$gte": month_ago}},
        {"_id": 0, "target_plan": 1},
    ).to_list(1000)
    new_mrr = sum(PLAN_PRICE_INR.get(t.get("target_plan"), 0) for t in paid_txns)

    # Churned MRR — approx: sum of plan prices of tenants that went to canceled this month
    canceled_tenants = await db.tenants.find(
        {
            "billing.subscription_status": "canceled",
            "billing.updated_at": {"$gte": month_ago},
        },
        {"_id": 0, "plan": 1, "billing.plan": 1},
    ).to_list(1000)
    churned_mrr = sum(
        PLAN_PRICE_INR.get(
            (t.get("billing") or {}).get("plan") or t.get("plan"), 0
        )
        for t in canceled_tenants
    )

    churn_rate_pct = round((canceled_this_month / active_total) * 100, 2) if active_total else 0.0

    return {
        "as_of": now_iso(),
        "currency": "INR",
        "mrr_inr": mrr,
        "arr_inr": mrr * 12,
        "mrr_by_plan": mrr_by_plan,
        "subscribers": {
            "active_total": active_total,
            "by_plan": by_plan,
            "trialing": trialing,
            "past_due": past_due,
            "free": free_tenants,
        },
        "movement_30d": {
            "new_mrr_inr": new_mrr,
            "churned_mrr_inr": churned_mrr,
            "net_mrr_inr": new_mrr - churned_mrr,
            "canceled_count": canceled_this_month,
            "new_subscriber_count": len(paid_txns),
            "churn_rate_pct": churn_rate_pct,
        },
    }


# =====================================================================
# GET /admin/billing/tenants   — per-tenant billing table
# =====================================================================

@router.get("/admin/billing/tenants")
async def tenants_billing_table(
    plan: Optional[str] = Query(None, description="Filter by plan tag"),
    status: Optional[str] = Query(None, description="Filter by subscription_status"),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=10, le=100),
    user: dict = Depends(require_roles("super_admin")),
):
    q: dict = {}
    if plan:
        q["plan"] = plan
    if status:
        q["billing.subscription_status"] = status

    total = await db.tenants.count_documents(q)
    rows = await (
        db.tenants
        .find(q, {"_id": 0, "id": 1, "name": 1, "slug": 1, "plan": 1, "billing": 1, "created_at": 1})
        .sort("created_at", -1)
        .skip((page - 1) * per_page)
        .limit(per_page)
        .to_list(per_page)
    )

    # Enrich each row with student count + counsellor count + MRR contribution
    enriched = []
    for t in rows:
        tid = t["id"]
        billing = t.get("billing") or {}
        this_plan = t.get("plan") or PLAN_FREE
        mrr = PLAN_PRICE_INR.get(this_plan, 0) if billing.get("subscription_status") in ACTIVE_STATUSES else 0

        student_count = await db.students.count_documents({"tenant_id": tid})
        counsellor_count = await db.users.count_documents({
            "tenant_id": tid,
            "role": {"$in": ["counsellor", "manager", "staff"]},
        })

        enriched.append({
            "tenant_id": tid,
            "name": t.get("name"),
            "slug": t.get("slug"),
            "plan": this_plan,
            "subscription_status": billing.get("subscription_status"),
            "stripe_customer_id": billing.get("stripe_customer_id"),
            "stripe_subscription_id": billing.get("stripe_subscription_id"),
            "current_period_end": billing.get("current_period_end"),
            "mrr_inr": mrr,
            "student_count": student_count,
            "counsellor_count": counsellor_count,
            "limits": PLAN_LIMITS.get(this_plan, PLAN_LIMITS[PLAN_FREE]),
            "created_at": t.get("created_at"),
            "last_billing_update": billing.get("updated_at"),
        })

    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": max(1, (total + per_page - 1) // per_page),
        "items": enriched,
    }


# =====================================================================
# POST /admin/billing/sync-from-stripe   — reconciliation
# =====================================================================

@router.post("/admin/billing/sync-from-stripe")
async def sync_from_stripe(user: dict = Depends(require_roles("super_admin"))):
    """Walk every tenant with a stripe_subscription_id, re-read Stripe, update
    the local billing sub-doc. Guards against webhook drift.

    Batched: at most ~100 tenants per call; returns counts so an operator can
    invoke it again if there are more.
    """
    tenants_with_sub = await db.tenants.find(
        {"billing.stripe_subscription_id": {"$exists": True, "$ne": None}},
        {"_id": 0, "id": 1, "billing.stripe_subscription_id": 1},
    ).limit(100).to_list(100)

    updated = 0
    errors: list[dict] = []
    for t in tenants_with_sub:
        sub_id = (t.get("billing") or {}).get("stripe_subscription_id")
        if not sub_id:
            continue
        try:
            sub = stripe.Subscription.retrieve(sub_id)
        except stripe.error.StripeError as e:
            errors.append({"tenant_id": t["id"], "error": str(e)[:120]})
            continue

        # Reuse the same helper the webhook uses
        from services.billing import upsert_tenant_billing, plan_from_subscription
        plan = plan_from_subscription(sub) or None
        # Stripe SDK v14 removed current_period_end from the top-level
        # Subscription object; it now lives on the first item. Fall back
        # gracefully so old + new SDKs both work.
        cpe = getattr(sub, "current_period_end", None)
        if cpe is None:
            try:
                first_item = (sub.get("items") or {}).get("data", [None])[0]
                if first_item:
                    cpe = first_item.get("current_period_end")
            except Exception:
                cpe = None

        await upsert_tenant_billing(
            t["id"],
            plan=plan,
            stripe_customer_id=sub.customer,
            stripe_subscription_id=sub.id,
            subscription_status=sub.status,
            current_period_end=cpe,
        )
        updated += 1

    await log_activity(
        tenant_id=None, actor=user,
        action="admin.billing.sync_from_stripe",
        target_type="platform", target_id=None,
        target_name="stripe reconciliation",
        meta={"updated": updated, "error_count": len(errors)},
    )
    logger.info("admin billing sync: updated=%d errors=%d", updated, len(errors))
    return {"updated": updated, "errors": errors}


# =====================================================================
# GET /admin/billing/recent-transactions   — feed for the dashboard sidebar
# =====================================================================

@router.get("/admin/billing/recent-transactions")
async def recent_transactions(
    limit: int = Query(20, ge=1, le=100),
    user: dict = Depends(require_roles("super_admin")),
):
    rows = await db.payment_transactions.find(
        {},
        {"_id": 0},
    ).sort("created_at", -1).limit(limit).to_list(limit)

    # Enrich each row with tenant name for readability
    tenant_ids = list({r.get("tenant_id") for r in rows if r.get("tenant_id")})
    tenants = {
        t["id"]: t.get("name")
        for t in await db.tenants.find({"id": {"$in": tenant_ids}}, {"_id": 0, "id": 1, "name": 1}).to_list(100)
    }
    for r in rows:
        r["tenant_name"] = tenants.get(r.get("tenant_id"), "—")
    return {"items": rows}
