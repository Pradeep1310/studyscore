"""Agency settings: reporting currency + commission estimate."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from core.db import db
from core.security import get_current_user, require_roles
from services.currency import (
    SUPPORTED_CURRENCIES, normalise_currency, tenant_currency_settings,
)

router = APIRouter(tags=["settings"])


class CurrencySettingsRequest(BaseModel):
    currency: str
    avg_commission_estimate: Optional[float] = Field(default=None, gt=0)


async def _tenant(user: dict) -> dict:
    tenant = await db.tenants.find_one({"id": user["tenant_id"]}, {"_id": 0})
    return tenant or {}


@router.get("/settings/currency")
async def get_currency_settings(user: dict = Depends(get_current_user)):
    settings = tenant_currency_settings(await _tenant(user))
    settings["supported"] = [
        {"code": code, "label": label, "locale": locale,
         "default_estimate": estimate}
        for code, (label, locale, estimate) in SUPPORTED_CURRENCIES.items()
    ]
    return settings


@router.put("/settings/currency")
async def update_currency_settings(
    req: CurrencySettingsRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    code = str(req.currency or "").strip().upper()
    if code not in SUPPORTED_CURRENCIES:
        raise HTTPException(
            400, f"Unsupported currency. Choose one of: "
                 f"{', '.join(SUPPORTED_CURRENCIES)}")
    await db.tenants.update_one(
        {"id": user["tenant_id"]},
        {"$set": {"currency": normalise_currency(code),
                  "avg_commission_estimate": req.avg_commission_estimate}},
    )
    return tenant_currency_settings(await _tenant(user))
