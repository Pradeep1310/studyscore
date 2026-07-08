"""Billing routes — plans catalogue, checkout, unauth status polling, webhook."""
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

import stripe
from fastapi import APIRouter, Depends, HTTPException, Request

from core.db import db
from core.logger import logger
from core.security import get_current_user, require_roles
from core.tenancy import log_activity, now_iso
from models.billing import (
    CheckoutRequest, CheckoutResponse, PlanInfo,
    PLAN_FREE, PLAN_PRO, PLAN_SCALE,
    LOOKUP_PRO_MONTHLY, LOOKUP_SCALE_MONTHLY, LOOKUP_TO_PLAN,
    PLAN_LIMITS,
)
from services.billing import (
    find_price_id, get_billing_state, upsert_tenant_billing,
    plan_from_subscription,
)


router = APIRouter(tags=["billing"])

stripe.api_key = os.environ.get("STRIPE_SECRET_KEY") or "sk_test_emergent"
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")


# =====================================================================
# GET /billing/plans   — public catalogue for the Billing UI
# =====================================================================

@router.get("/billing/plans")
async def list_plans(user: dict = Depends(get_current_user)):
    """Return the three plan cards + the current tenant's plan flag.

    Only Pro and Scale are Stripe products; Free is the default at signup.
    """
    current = await get_billing_state(user["tenant_id"])
    current_plan = current["plan"]

    cards = [
        PlanInfo(
            plan=PLAN_FREE, label="Free",
            price_inr_monthly=0,
            limits=PLAN_LIMITS[PLAN_FREE],
            stripe_lookup_key=None,
            is_current=(current_plan == PLAN_FREE),
        ),
        PlanInfo(
            plan=PLAN_PRO, label="Pro",
            price_inr_monthly=5900,
            limits=PLAN_LIMITS[PLAN_PRO],
            stripe_lookup_key=LOOKUP_PRO_MONTHLY,
            is_current=(current_plan == PLAN_PRO),
        ),
        PlanInfo(
            plan=PLAN_SCALE, label="Scale",
            price_inr_monthly=19900,
            limits=PLAN_LIMITS[PLAN_SCALE],
            stripe_lookup_key=LOOKUP_SCALE_MONTHLY,
            is_current=(current_plan == PLAN_SCALE),
        ),
    ]
    return {"current_plan": current_plan, "plans": [p.model_dump() for p in cards]}


# =====================================================================
# GET /billing/state   — full billing state incl. Stripe metadata
# =====================================================================

@router.get("/billing/state")
async def get_state(user: dict = Depends(require_roles("agency_owner", "manager"))):
    state = await get_billing_state(user["tenant_id"])
    return state


# =====================================================================
# POST /billing/checkout   — start a Stripe Checkout session
# =====================================================================

@router.post("/billing/checkout", response_model=CheckoutResponse)
async def create_checkout(
    req: CheckoutRequest,
    user: dict = Depends(require_roles("agency_owner")),
):
    tenant_id = user["tenant_id"]
    target_plan = LOOKUP_TO_PLAN[req.lookup_key]

    # 1. Refuse if the tenant already runs this plan with an active sub
    state = await get_billing_state(tenant_id)
    billing = state["billing"] or {}
    if state["plan"] == target_plan and billing.get("subscription_status") in ("active", "trialing"):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "already_subscribed",
                "message": f"Your workspace is already on the {target_plan.title()} plan.",
                "plan": target_plan,
            },
        )

    # 2. Resolve the current price id via lookup_key (never hardcode price_)
    price_id = find_price_id(req.lookup_key)
    if not price_id:
        logger.error("Stripe price not found for lookup_key=%s", req.lookup_key)
        raise HTTPException(500, f"Price for {req.lookup_key} not configured on Stripe.")

    # 3. Build session
    origin = req.origin_url.rstrip("/")
    success_url = f"{origin}/settings/billing?checkout=success&session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{origin}/settings/billing?checkout=cancel"

    kwargs = {
        "line_items": [{"price": price_id, "quantity": 1}],
        "mode": "subscription",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": tenant_id,
        "customer_email": user["email"],
        "metadata": {
            "tenant_id": tenant_id,
            "user_id": user["id"],
            "lookup_key": req.lookup_key,
            "target_plan": target_plan,
        },
        "subscription_data": {
            "metadata": {
                "tenant_id": tenant_id,
                "target_plan": target_plan,
            },
        },
    }
    # India account — Stripe Tax not supported → tax_mode='diy'. Stripe just
    # processes the payment; the agency handles GST filing themselves. If
    # the sandbox is later switched to a Stripe-Tax-supported country, flip
    # this to `automatic_tax={"enabled": True}` + billing_address_collection.

    try:
        session = stripe.checkout.Session.create(**kwargs)
    except stripe.error.StripeError as e:
        logger.exception("stripe checkout create failed")
        raise HTTPException(502, f"Stripe checkout failed: {e.user_message or str(e)}")

    # 4. Record intent in payment_transactions BEFORE returning the URL
    await db.payment_transactions.insert_one({
        "id": str(uuid.uuid4()),
        "session_id": session.id,
        "tenant_id": tenant_id,
        "user_id": user["id"],
        "lookup_key": req.lookup_key,
        "target_plan": target_plan,
        "amount_paise": (stripe.Price.retrieve(price_id).unit_amount or 0),
        "currency": "inr",
        "status": "initiated",
        "payment_status": "pending",
        "created_at": now_iso(),
        "updated_at": now_iso(),
    })

    await upsert_tenant_billing(
        tenant_id, last_checkout_session_id=session.id,
    )
    await log_activity(
        tenant_id=tenant_id, actor=user,
        action="billing.checkout_started",
        target_type="tenant", target_id=tenant_id,
        target_name=user.get("full_name"),
        meta={"target_plan": target_plan, "session_id": session.id},
    )
    return CheckoutResponse(checkout_url=session.url, session_id=session.id)


# =====================================================================
# GET /payments/status/{session_id}  — unauthenticated poll
# =====================================================================

@router.get("/payments/status/{session_id}")
async def get_status(session_id: str):
    record = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
    if not record:
        raise HTTPException(404, "Transaction not found")

    # Webhook fallback: if still pending, reconcile inline via Stripe API.
    if record.get("payment_status") != "paid":
        try:
            s = stripe.checkout.Session.retrieve(session_id)
            if s.payment_status == "paid" or s.status == "complete":
                await _mark_paid_and_upgrade(session_id, s)
                record = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
        except stripe.error.StripeError:
            pass

    return {
        "session_id": record["session_id"],
        "status": record["status"],
        "payment_status": record["payment_status"],
        "target_plan": record.get("target_plan"),
        "tenant_id": record.get("tenant_id"),
    }


async def _mark_paid_and_upgrade(session_id: str, session_obj) -> None:
    """Idempotent — guarded by `payment_status != 'paid'`."""
    now = now_iso()
    tenant_id = (session_obj.get("metadata") or {}).get("tenant_id") if isinstance(session_obj, dict) else (session_obj.metadata or {}).get("tenant_id")
    target_plan = (session_obj.get("metadata") or {}).get("target_plan") if isinstance(session_obj, dict) else (session_obj.metadata or {}).get("target_plan")
    subscription_id = session_obj.get("subscription") if isinstance(session_obj, dict) else session_obj.subscription
    customer_id = session_obj.get("customer") if isinstance(session_obj, dict) else session_obj.customer
    payment_status = session_obj.get("payment_status") if isinstance(session_obj, dict) else session_obj.payment_status

    updated = await db.payment_transactions.update_one(
        {"session_id": session_id, "payment_status": {"$ne": "paid"}},
        {"$set": {
            "status": "completed",
            "payment_status": payment_status or "paid",
            "stripe_subscription_id": subscription_id,
            "stripe_customer_id": customer_id,
            "updated_at": now,
        }},
    )
    if updated.modified_count == 0:
        return   # already processed

    if tenant_id and target_plan and target_plan in (PLAN_PRO, PLAN_SCALE):
        # Fetch subscription for current_period_end
        cpe = None
        sub_status = None
        try:
            sub = stripe.Subscription.retrieve(subscription_id)
            # SDK v14 moved current_period_end onto items[].
            cpe = getattr(sub, "current_period_end", None)
            if cpe is None:
                first_item = (sub.get("items") or {}).get("data", [None])[0]
                if first_item:
                    cpe = first_item.get("current_period_end")
            sub_status = sub.status
        except Exception:
            logger.exception("Subscription lookup failed post-checkout")

        await upsert_tenant_billing(
            tenant_id,
            plan=target_plan,
            stripe_customer_id=customer_id,
            stripe_subscription_id=subscription_id,
            subscription_status=sub_status or "active",
            current_period_end=cpe,
        )
        logger.info("billing: tenant=%s upgraded to %s (sub=%s)", tenant_id, target_plan, subscription_id)


# =====================================================================
# POST /stripe/webhook  — signed events
# =====================================================================

@router.post("/stripe/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig, STRIPE_WEBHOOK_SECRET)
    except stripe.error.SignatureVerificationError:
        raise HTTPException(400, "Invalid signature")

    obj = event["data"]["object"]
    et = event["type"]
    logger.info("stripe webhook: %s", et)

    if et == "checkout.session.completed":
        await _mark_paid_and_upgrade(obj["id"], obj)

    elif et in ("customer.subscription.updated", "customer.subscription.created"):
        # Keep tenant plan + subscription status in sync
        tenant_id = (obj.get("metadata") or {}).get("tenant_id")
        if tenant_id:
            plan = plan_from_subscription(obj) or None
            await upsert_tenant_billing(
                tenant_id,
                plan=plan,
                stripe_customer_id=obj.get("customer"),
                stripe_subscription_id=obj.get("id"),
                subscription_status=obj.get("status"),
                current_period_end=obj.get("current_period_end"),
            )
            logger.info("billing sub sync: tenant=%s plan=%s status=%s", tenant_id, plan, obj.get("status"))

    elif et == "customer.subscription.deleted":
        tenant_id = (obj.get("metadata") or {}).get("tenant_id")
        if tenant_id:
            await upsert_tenant_billing(
                tenant_id,
                plan=PLAN_FREE,
                subscription_status="canceled",
                stripe_subscription_id=None,
            )
            logger.info("billing sub deleted: tenant=%s reverted to free", tenant_id)

    elif et == "invoice.payment_failed":
        tenant_id = ((obj.get("subscription_details") or {}).get("metadata") or {}).get("tenant_id")
        if not tenant_id:
            try:
                sub = stripe.Subscription.retrieve(obj["subscription"])
                tenant_id = (sub.metadata or {}).get("tenant_id")
            except Exception:
                tenant_id = None
        if tenant_id:
            await upsert_tenant_billing(tenant_id, subscription_status="past_due")

    return {"status": "ok"}
