"""Billing request/response models — plan lookups, checkout, tenant billing state."""
from typing import Optional, Literal
from pydantic import BaseModel, Field


# The canonical plan tags we store on tenants.plan
PLAN_FREE = "free"
PLAN_PRO = "pro"
PLAN_SCALE = "scale"

# Stripe lookup_keys — must match /app/backend/scripts/setup_stripe.py
LOOKUP_PRO_MONTHLY = "erp_pro_monthly"
LOOKUP_SCALE_MONTHLY = "erp_scale_monthly"

LOOKUP_TO_PLAN = {
    LOOKUP_PRO_MONTHLY: PLAN_PRO,
    LOOKUP_SCALE_MONTHLY: PLAN_SCALE,
}


# Soft caps per plan — enforced on writes
PLAN_LIMITS = {
    PLAN_FREE:  {"students": 50,    "counsellors": 2,        "ads_sync": False, "ai_credits_per_month": 25},
    PLAN_PRO:   {"students": 500,   "counsellors": 10,       "ads_sync": True,  "ai_credits_per_month": 500},
    PLAN_SCALE: {"students": 10**9, "counsellors": 10**9,    "ads_sync": True,  "ai_credits_per_month": 10**9},
}


class CheckoutRequest(BaseModel):
    lookup_key: Literal["erp_pro_monthly", "erp_scale_monthly"]
    origin_url: str = Field(..., description="Frontend origin — used to build success/cancel URLs")


class CheckoutResponse(BaseModel):
    checkout_url: str
    session_id: str


class PlanInfo(BaseModel):
    plan: str
    label: str
    price_inr_monthly: int
    limits: dict
    stripe_lookup_key: Optional[str] = None
    is_current: bool = False
