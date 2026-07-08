"""FastAPI routes for the Meta Ads Custom Audience integration.

Endpoints (mirror of Google Ads):
    GET  /api/integrations/meta/status       Card state hydration
    GET  /api/integrations/meta/connect      OAuth start (returns authorization_url)
    GET  /api/integrations/meta/callback     OAuth landing (public — Meta redirects here)
    POST /api/integrations/meta/config       Save ad_account_id, custom_audience_id, ToS
    POST /api/integrations/meta/validate     Dry-run vault decrypt
    POST /api/integrations/meta/disconnect   Revoke + delete credential
    GET  /api/integrations/meta/jobs         Recent sync history (last 10)

Auth model matches Google Ads: /callback is PUBLIC; every other route
requires tenant-admin (agency_owner or manager).
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, field_validator

from ..models import (
    MetaAdsIntegration,
    MetaAdsLastError,
    TosConfirmation,
)
from ..security.token_vault import (
    TokenVault,
    VaultAuthenticationError,
    VaultConfigError,
)
from .oauth import (
    build_authorization_url,
    exchange_code,
    exchange_for_long_lived,
    fetch_email,
    revoke_access_token,
    sign_state,
    verify_and_consume_state,
)

logger = logging.getLogger("erp.integrations.meta_ads.routes")

router = APIRouter(prefix="/api/integrations/meta", tags=["integrations:meta_ads"])

PROVIDER = "meta_ads"


# =====================================================================
# Dependency helpers
# =====================================================================

def _db():
    from server import db as _mongo_db
    return _mongo_db


def _tenant_admin():
    from server import require_roles
    return require_roles("agency_owner", "manager")


def _vault() -> TokenVault:
    return TokenVault.from_env()


def _frontend_origin() -> str:
    return os.environ.get("FRONTEND_ORIGIN", "").rstrip("/")


# =====================================================================
# STATUS
# =====================================================================

@router.get("/status")
async def meta_status(user: dict = Depends(_tenant_admin())):
    tenant = await _db().tenants.find_one(
        {"id": user["tenant_id"]},
        {"_id": 0, "integrations.meta_ads": 1},
    )
    ma = (tenant or {}).get("integrations", {}).get("meta_ads") or MetaAdsIntegration.default_mongo()
    return {"provider": PROVIDER, "meta_ads": ma}


# =====================================================================
# CONNECT — GET /connect
# =====================================================================

RATE_LIMIT_CONNECT_PER_HOUR = 10


@router.get("/connect")
async def meta_connect(user: dict = Depends(_tenant_admin())):
    db = _db()

    from datetime import timedelta
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    recent = await db.oauth_states.count_documents({
        "tenant_id": user["tenant_id"],
        "provider": PROVIDER,
        "created_at": {"$gte": cutoff},
    })
    if recent >= RATE_LIMIT_CONNECT_PER_HOUR:
        raise HTTPException(429, "Too many connect attempts. Try again in an hour.")

    try:
        state = await sign_state(db, tenant_id=user["tenant_id"], user_id=user["id"])
        url = build_authorization_url(state)
    except RuntimeError as exc:
        logger.error("Meta OAuth config missing: %s", exc)
        raise HTTPException(503, "Meta integration is not configured yet. Contact platform admin.") from exc

    return {"authorization_url": url}


# =====================================================================
# CALLBACK — GET /callback (public)
# =====================================================================

@router.get("/callback")
async def meta_callback(
    request: Request,
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
):
    db = _db()
    frontend = _frontend_origin()

    try:
        ctx = await verify_and_consume_state(db, state)
    except ValueError:
        return RedirectResponse(f"{frontend}/settings/integrations?meta=state_error", status_code=302)

    if error or not code:
        await _set_last_error(
            ctx.tenant_id,
            code="META_CONNECT_DENIED",
            message_safe="You cancelled the Meta connection. Try again if this was unintended.",
        )
        return RedirectResponse(f"{frontend}/settings/integrations?meta=denied", status_code=302)

    # 1) Exchange auth code → short-lived user access token
    try:
        short_token_resp = await exchange_code(code)
    except httpx.HTTPStatusError as exc:
        logger.warning("Meta token exchange failed: status=%s", exc.response.status_code)
        await _set_last_error(
            ctx.tenant_id,
            code="META_TOKEN_EXCHANGE_FAILED",
            message_safe="Meta rejected the authorization code. Please retry.",
        )
        return RedirectResponse(f"{frontend}/settings/integrations?meta=exchange_failed", status_code=302)
    except Exception:
        logger.exception("Unexpected error during Meta token exchange")
        await _set_last_error(
            ctx.tenant_id,
            code="META_TOKEN_EXCHANGE_ERROR",
            message_safe="Something went wrong exchanging the Meta authorization code. Please retry.",
        )
        return RedirectResponse(f"{frontend}/settings/integrations?meta=exchange_failed", status_code=302)

    short_token = short_token_resp.get("access_token")
    if not short_token:
        return RedirectResponse(f"{frontend}/settings/integrations?meta=no_token", status_code=302)

    # 2) Trade short-lived for long-lived (~60 days)
    try:
        long_resp = await exchange_for_long_lived(short_token)
        long_token = long_resp.get("access_token") or short_token
    except Exception:
        logger.exception("Meta long-lived exchange failed; falling back to short-lived token")
        long_token = short_token

    email = await fetch_email(long_token)

    # 3) Revoke any existing credential before overwriting
    await _revoke_and_delete_existing_credential(ctx.tenant_id)

    # 4) Encrypt + persist
    try:
        vault = _vault()
        enc = vault.encrypt(long_token, tenant_id=ctx.tenant_id, provider=PROVIDER)
    except VaultConfigError:
        logger.exception("Vault config error during meta callback")
        await _set_last_error(
            ctx.tenant_id,
            code="INTERNAL_VAULT_ERROR",
            message_safe="Internal error securing your Meta credentials. Please contact support.",
        )
        return RedirectResponse(f"{frontend}/settings/integrations?meta=vault_error", status_code=302)

    now = datetime.now(timezone.utc).isoformat()
    await db.integration_credentials.insert_one({
        "tenant_id": ctx.tenant_id,
        "provider": PROVIDER,
        "ciphertext": enc["ciphertext"],
        "nonce": enc["nonce"],
        "key_version": enc["key_version"],
        "created_at": now,
        "rotated_at": None,
    })

    await db.tenants.update_one(
        {"id": ctx.tenant_id},
        {"$set": {
            "integrations.meta_ads.connected": False,
            "integrations.meta_ads.connection_status": "connected_pending_config",
            "integrations.meta_ads.connected_email": email,
            "integrations.meta_ads.connected_by_user_id": ctx.user_id,
            "integrations.meta_ads.connected_at": now,
            "integrations.meta_ads.last_error": None,
        }},
    )

    logger.info("Meta Ads connected for tenant=%s user=%s", ctx.tenant_id, ctx.user_id)
    return RedirectResponse(f"{frontend}/settings/integrations?meta=configure", status_code=302)


# =====================================================================
# CONFIG — POST /config
# =====================================================================

_NUMERIC_RX = re.compile(r"^\d{5,20}$")


class MetaConfigRequest(BaseModel):
    ad_account_id: str
    custom_audience_id: Optional[str] = None
    business_id: Optional[str] = None
    tos_accepted: bool

    @field_validator("ad_account_id")
    @classmethod
    def _clean_ad_account_id(cls, v: str) -> str:
        # Strip 'act_' prefix + any whitespace; keep pure digits
        s = (v or "").strip().replace("act_", "")
        digits = re.sub(r"\D", "", s)
        if not _NUMERIC_RX.match(digits):
            raise ValueError("ad_account_id must be 5-20 digits (act_ prefix optional)")
        return digits

    @field_validator("custom_audience_id")
    @classmethod
    def _clean_audience_id(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        digits = re.sub(r"\D", "", v)
        if not _NUMERIC_RX.match(digits):
            raise ValueError("custom_audience_id must be 5-20 digits")
        return digits

    @field_validator("business_id")
    @classmethod
    def _clean_business_id(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        digits = re.sub(r"\D", "", v)
        if not _NUMERIC_RX.match(digits):
            raise ValueError("business_id must be 5-20 digits")
        return digits


@router.post("/config")
async def meta_config(req: MetaConfigRequest, user: dict = Depends(_tenant_admin())):
    if not req.tos_accepted:
        raise HTTPException(400, "You must accept the Meta Custom Audience Terms of Service to save configuration.")
    db = _db()
    tenant = await db.tenants.find_one(
        {"id": user["tenant_id"]}, {"_id": 0, "integrations.meta_ads": 1},
    )
    ma = (tenant or {}).get("integrations", {}).get("meta_ads") or {}
    if ma.get("connection_status") not in ("connected_pending_config", "connected"):
        raise HTTPException(400, "Connect Meta Ads first before saving configuration.")

    tos = TosConfirmation(
        by_user_id=user["id"],
        at=datetime.now(timezone.utc).isoformat(),
    ).model_dump()

    is_complete = bool(req.custom_audience_id)
    new_status = "connected" if is_complete else "connected_pending_config"

    await db.tenants.update_one(
        {"id": user["tenant_id"]},
        {"$set": {
            "integrations.meta_ads.ad_account_id": req.ad_account_id,
            "integrations.meta_ads.custom_audience_id": req.custom_audience_id,
            "integrations.meta_ads.business_id": req.business_id,
            "integrations.meta_ads.tos_confirmed": tos,
            "integrations.meta_ads.connection_status": new_status,
            "integrations.meta_ads.connected": new_status == "connected",
            "integrations.meta_ads.last_error": None,
        }},
    )
    try:
        from server import log_activity
        await log_activity(
            tenant_id=user["tenant_id"], actor=user,
            action="integration.meta_ads.configured",
            target_type="integration", target_id=None,
            target_name="Meta Ads",
            meta={"status": new_status},
        )
    except Exception:
        logger.exception("meta config audit log failed (non-fatal)")
    return {"ok": True, "status": new_status}


# =====================================================================
# VALIDATE — POST /validate
# =====================================================================

@router.post("/validate")
async def meta_validate(user: dict = Depends(_tenant_admin())):
    """Vault decrypt round-trip — proves the credential is intact and readable.

    A full Meta debug_token check would require the actual token; we run it
    inside the vault decrypt to avoid pulling the token into logs.
    """
    db = _db()
    tenant_id = user["tenant_id"]

    cred = await db.integration_credentials.find_one(
        {"tenant_id": tenant_id, "provider": PROVIDER}, {"_id": 0},
    )
    if not cred:
        raise HTTPException(400, "No Meta credentials on file. Connect Meta Ads first.")

    try:
        _ = _vault().decrypt(cred, tenant_id=tenant_id, provider=PROVIDER)
    except VaultAuthenticationError as exc:
        logger.error("Vault decrypt failed during meta validate: tenant=%s", tenant_id)
        await _set_last_error(
            tenant_id,
            code="INTERNAL_VAULT_ERROR",
            message_safe="Stored credentials could not be authenticated. Reconnect Meta Ads.",
        )
        raise HTTPException(500, "Vault authentication failed. Reconnect Meta Ads.") from exc

    return {
        "ok": True,
        "note": "Vault decrypt succeeded — Meta credentials are intact.",
    }


# =====================================================================
# DISCONNECT — POST /disconnect
# =====================================================================

@router.post("/disconnect")
async def meta_disconnect(user: dict = Depends(_tenant_admin())):
    revoked = await _revoke_and_delete_existing_credential(user["tenant_id"])
    await _db().tenants.update_one(
        {"id": user["tenant_id"]},
        {"$set": {"integrations.meta_ads": MetaAdsIntegration.default_mongo()}},
    )
    try:
        from server import log_activity
        await log_activity(
            tenant_id=user["tenant_id"], actor=user,
            action="integration.meta_ads.disconnected",
            target_type="integration", target_id=None,
            target_name="Meta Ads",
            meta={"revoked_at_meta": revoked},
        )
    except Exception:
        logger.exception("meta disconnect audit log failed (non-fatal)")
    return {"ok": True, "revoked_at_meta": revoked}


# =====================================================================
# JOBS — GET /jobs
# =====================================================================

@router.get("/jobs")
async def meta_jobs(
    limit: int = Query(10, ge=1, le=50),
    user: dict = Depends(_tenant_admin()),
):
    cursor = _db().audience_sync_jobs.find(
        {"tenant_id": user["tenant_id"], "provider": PROVIDER},
        {"_id": 0},
    ).sort("created_at", -1).limit(limit)
    return await cursor.to_list(limit)


# =====================================================================
# Internal helpers
# =====================================================================

async def _set_last_error(tenant_id: str, code: str, message_safe: str) -> None:
    err = MetaAdsLastError(
        code=code,
        message_safe=message_safe,
        at=datetime.now(timezone.utc).isoformat(),
    ).model_dump()
    await _db().tenants.update_one(
        {"id": tenant_id},
        {"$set": {
            "integrations.meta_ads.last_error": err,
            "integrations.meta_ads.connection_status": "error",
        }},
    )


async def _revoke_and_delete_existing_credential(tenant_id: str) -> bool:
    db = _db()
    cred = await db.integration_credentials.find_one({"tenant_id": tenant_id, "provider": PROVIDER})
    if not cred:
        return True

    revoked = False
    try:
        plaintext = _vault().decrypt(cred, tenant_id=tenant_id, provider=PROVIDER)
        revoked = await revoke_access_token(plaintext)
    except VaultAuthenticationError:
        logger.warning("Could not decrypt meta credential for revoke (tenant=%s)", tenant_id)
    except Exception:
        logger.exception("Unexpected error during meta revoke")

    await db.integration_credentials.delete_one({"tenant_id": tenant_id, "provider": PROVIDER})
    return revoked
