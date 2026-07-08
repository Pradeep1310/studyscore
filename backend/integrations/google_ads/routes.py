"""FastAPI routes for the Google Ads integration.

Endpoints (spec §6.7):
    GET  /api/integrations/google/status       Card state hydration
    GET  /api/integrations/google/connect      OAuth start (302 redirect)
    GET  /api/integrations/google/callback     OAuth landing (public, Google posts here)
    POST /api/integrations/google/config       Save customer_id, tos, user_list_id
    POST /api/integrations/google/validate     Dry-run (Step 3 implements the real call)
    POST /api/integrations/google/disconnect   Revoke + delete credential
    GET  /api/integrations/google/jobs         Recent sync history (last 10)

Auth model:
    /callback is PUBLIC — the browser lands here from Google, no JWT is
    present. Trust is anchored entirely in the state token (§5.2).
    Every other route requires tenant-admin auth: agency_owner or manager.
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
from pydantic import BaseModel, Field, field_validator

from ..models import (
    GoogleAdsIntegration,
    GoogleAdsLastError,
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
    extract_email_from_id_token,
    revoke_refresh_token,
    sign_state,
    verify_and_consume_state,
)

logger = logging.getLogger("erp.integrations.google_ads.routes")

router = APIRouter(prefix="/api/integrations/google", tags=["integrations:google_ads"])

PROVIDER = "google_ads"


# =====================================================================
# Dependency injection — DB handle + auth guard, imported lazily to avoid
# circular imports with server.py.
# =====================================================================

def _db():
    from server import db as _mongo_db
    return _mongo_db


def _tenant_admin():
    """Dependency wrapper — reuses server.require_roles('agency_owner','manager')."""
    from server import require_roles
    return require_roles("agency_owner", "manager")


def _vault() -> TokenVault:
    """Construct vault from env on every call.

    Fast (env dict lookup); no filesystem I/O. Keeps a single source of truth
    and picks up TOKEN_ENC_KEY_ACTIVE bumps without a process restart.
    """
    return TokenVault.from_env()


def _frontend_origin() -> str:
    """URL for post-callback redirects. Falls back to a safe default."""
    return os.environ.get("FRONTEND_ORIGIN", "").rstrip("/")


# =====================================================================
# STATUS
# =====================================================================

@router.get("/status")
async def google_status(user: dict = Depends(_tenant_admin())):
    """Return the tenant's google_ads sub-doc for the settings card."""
    tenant = await _db().tenants.find_one(
        {"id": user["tenant_id"]},
        {"_id": 0, "integrations.google_ads": 1},
    )
    ga = (tenant or {}).get("integrations", {}).get("google_ads") or GoogleAdsIntegration.default_mongo()
    # Never leak the credential existence via this endpoint's shape;
    # sub-doc contains no secrets by design.
    return {"provider": PROVIDER, "google_ads": ga}


# =====================================================================
# CONNECT — GET /connect  → 302 to Google
# =====================================================================

RATE_LIMIT_CONNECT_PER_HOUR = 10   # spec §6.7


@router.get("/connect")
async def google_connect(user: dict = Depends(_tenant_admin())):
    """Start the OAuth flow.

    Returns JSON `{"authorization_url": "..."}` — the browser then does a
    top-level navigation via `window.location.href = data.authorization_url`.
    We return JSON (not a 302) because the endpoint is JWT-protected via
    Authorization header, and browsers cannot attach that header to a
    plain <a href> click. The state token still enforces CSRF + tenant
    binding all the way through Google and back.
    """
    db = _db()

    # Rate limit: max 10 connect attempts per tenant per rolling hour.
    from datetime import timedelta
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    recent = await db.oauth_states.count_documents({
        "tenant_id": user["tenant_id"],
        "created_at": {"$gte": cutoff},
    })
    if recent >= RATE_LIMIT_CONNECT_PER_HOUR:
        raise HTTPException(429, "Too many connect attempts. Try again in an hour.")

    try:
        state = await sign_state(db, tenant_id=user["tenant_id"], user_id=user["id"])
        url = build_authorization_url(state)
    except RuntimeError as exc:
        # Missing GOOGLE_OAUTH_* env vars
        logger.error("OAuth config missing: %s", exc)
        raise HTTPException(503, "Google integration is not configured yet. Contact platform admin.") from exc

    return {"authorization_url": url}


# =====================================================================
# CALLBACK — GET /callback  (public)
# =====================================================================

@router.get("/callback")
async def google_callback(
    request: Request,
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
):
    """Public callback — the browser lands here after Google user consent.

    Trust chain: state token (HMAC-signed + single-use in oauth_states).
    Never trust cookies or any other request property for tenant_id.
    """
    db = _db()
    frontend = _frontend_origin()

    # 1) Verify + consume state FIRST — before touching anything else.
    try:
        ctx = await verify_and_consume_state(db, state)
    except ValueError:
        # Do not distinguish expired vs invalid vs replayed — same message.
        return RedirectResponse(f"{frontend}/settings/integrations?google=state_error", status_code=302)

    # 2) User denied consent, or Google-side error
    if error or not code:
        await _set_last_error(
            ctx.tenant_id,
            code="GOOGLE_CONNECT_DENIED",
            message_safe="You cancelled the Google connection. Try again if this was unintended.",
        )
        return RedirectResponse(f"{frontend}/settings/integrations?google=denied", status_code=302)

    # 3) Exchange the code for tokens
    try:
        token_resp = await exchange_code(code)
    except httpx.HTTPStatusError as exc:
        logger.warning("Token exchange failed: status=%s", exc.response.status_code)
        await _set_last_error(
            ctx.tenant_id,
            code="GOOGLE_TOKEN_EXCHANGE_FAILED",
            message_safe="Google rejected the authorization code. Please retry.",
        )
        return RedirectResponse(f"{frontend}/settings/integrations?google=exchange_failed", status_code=302)
    except Exception:  # noqa: BLE001
        logger.exception("Unexpected error during token exchange")
        await _set_last_error(
            ctx.tenant_id,
            code="GOOGLE_TOKEN_EXCHANGE_ERROR",
            message_safe="Something went wrong exchanging the Google authorization code. Please retry.",
        )
        return RedirectResponse(f"{frontend}/settings/integrations?google=exchange_failed", status_code=302)

    refresh_token = token_resp.get("refresh_token")
    if not refresh_token:
        # With prompt=consent this should never happen — but if it does, do
        # not persist a broken (access-only) credential.
        return RedirectResponse(
            f"{frontend}/settings/integrations?google=retry_no_refresh_token",
            status_code=302,
        )

    email = extract_email_from_id_token(token_resp.get("id_token"))

    # 4) Revoke any existing credential BEFORE overwriting (§5.3)
    await _revoke_and_delete_existing_credential(ctx.tenant_id)

    # 5) Encrypt + persist the new refresh token in isolated collection
    try:
        vault = _vault()
        enc = vault.encrypt(refresh_token, tenant_id=ctx.tenant_id, provider=PROVIDER)
    except VaultConfigError:
        logger.exception("Vault config error during callback")
        await _set_last_error(
            ctx.tenant_id,
            code="INTERNAL_VAULT_ERROR",
            message_safe="Internal error securing your Google credentials. Please contact support.",
        )
        return RedirectResponse(f"{frontend}/settings/integrations?google=vault_error", status_code=302)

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

    # 6) Update tenant status → connected_pending_config
    await db.tenants.update_one(
        {"id": ctx.tenant_id},
        {"$set": {
            "integrations.google_ads.connected": False,  # not "operational" until config saved
            "integrations.google_ads.connection_status": "connected_pending_config",
            "integrations.google_ads.connected_email": email,
            "integrations.google_ads.connected_by_user_id": ctx.user_id,
            "integrations.google_ads.connected_at": now,
            "integrations.google_ads.last_error": None,
        }},
    )

    logger.info("Google Ads connected for tenant=%s user=%s", ctx.tenant_id, ctx.user_id)
    return RedirectResponse(f"{frontend}/settings/integrations?google=configure", status_code=302)


# =====================================================================
# CONFIG — POST /config
# =====================================================================

_CUSTOMER_ID_RX = re.compile(r"^\d{10}$")


class GoogleConfigRequest(BaseModel):
    google_customer_id: str
    login_account_id: Optional[str] = None
    user_list_id: Optional[str] = None
    tos_accepted: bool

    @field_validator("google_customer_id")
    @classmethod
    def _strip_and_validate(cls, v: str) -> str:
        digits_only = re.sub(r"\D", "", v or "")
        if not _CUSTOMER_ID_RX.match(digits_only):
            raise ValueError("google_customer_id must be exactly 10 digits (dashes ignored)")
        return digits_only

    @field_validator("login_account_id")
    @classmethod
    def _clean_login_id(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        digits = re.sub(r"\D", "", v)
        if not _CUSTOMER_ID_RX.match(digits):
            raise ValueError("login_account_id must be exactly 10 digits")
        return digits

    @field_validator("user_list_id")
    @classmethod
    def _clean_list_id(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        s = v.strip()
        if not s.isdigit():
            raise ValueError("user_list_id must be numeric")
        return s


@router.post("/config")
async def google_config(req: GoogleConfigRequest, user: dict = Depends(_tenant_admin())):
    """Save non-secret configuration for the Google Ads integration.

    Requires the tenant to already be at `connected_pending_config` or beyond.
    Setting the ToS confirmation is required before ingest can happen.
    """
    if not req.tos_accepted:
        raise HTTPException(400, "You must accept the Customer Match Terms of Service to save configuration.")
    db = _db()
    tenant = await db.tenants.find_one({"id": user["tenant_id"]}, {"_id": 0, "integrations.google_ads": 1})
    ga = (tenant or {}).get("integrations", {}).get("google_ads") or {}
    if ga.get("connection_status") not in ("connected_pending_config", "connected"):
        raise HTTPException(400, "Connect Google Ads first before saving configuration.")

    tos = TosConfirmation(
        by_user_id=user["id"],
        at=datetime.now(timezone.utc).isoformat(),
    ).model_dump()

    # If the tenant is filling in all required config for the first time,
    # promote status to "connected".
    is_complete = bool(req.user_list_id)
    new_status = "connected" if is_complete else "connected_pending_config"

    await db.tenants.update_one(
        {"id": user["tenant_id"]},
        {"$set": {
            "integrations.google_ads.google_customer_id": req.google_customer_id,
            "integrations.google_ads.login_account_id": req.login_account_id,
            "integrations.google_ads.user_list_id": req.user_list_id,
            "integrations.google_ads.tos_confirmed": tos,
            "integrations.google_ads.connection_status": new_status,
            "integrations.google_ads.connected": new_status == "connected",
            "integrations.google_ads.last_error": None,
        }},
    )
    try:
        from server import log_activity
        await log_activity(
            tenant_id=user["tenant_id"], actor=user,
            action="integration.google_ads.configured",
            target_type="integration", target_id=None,
            target_name="Google Ads",
            meta={"status": new_status},
        )
    except Exception:
        logger.exception("config audit log failed (non-fatal)")
    return {"ok": True, "status": new_status}


# =====================================================================
# VALIDATE — POST /validate (dry-run stub for Step 2)
# =====================================================================

@router.post("/validate")
async def google_validate(user: dict = Depends(_tenant_admin())):
    """Dry-run the Data Manager ingest with validate_only=true.

    Step 2 stub: verifies the credential decrypts under the correct AAD,
    proving the vault + oauth flow are wired end-to-end. Step 3 will replace
    this body with a real datamanager.googleapis.com validate_only call
    (§6.6, §8.4).
    """
    db = _db()
    tenant_id = user["tenant_id"]

    cred = await db.integration_credentials.find_one(
        {"tenant_id": tenant_id, "provider": PROVIDER},
        {"_id": 0},
    )
    if not cred:
        raise HTTPException(400, "No Google credentials on file. Connect Google Ads first.")

    try:
        _ = _vault().decrypt(cred, tenant_id=tenant_id, provider=PROVIDER)
    except VaultAuthenticationError as exc:
        # This is a corruption / cross-tenant / key mismatch signal — flag hard.
        logger.error("Vault decrypt failed during validate: tenant=%s", tenant_id)
        await _set_last_error(
            tenant_id,
            code="INTERNAL_VAULT_ERROR",
            message_safe="Stored credentials could not be authenticated. Reconnect Google Ads.",
        )
        raise HTTPException(500, "Vault authentication failed. Reconnect Google Ads.") from exc

    return {
        "ok": True,
        "step": 2,
        "note": "Vault decrypt succeeded — credentials are intact. Real Data Manager validate_only call ships in Step 3.",
    }


# =====================================================================
# DISCONNECT — POST /disconnect
# =====================================================================

@router.post("/disconnect")
async def google_disconnect(user: dict = Depends(_tenant_admin())):
    """Revoke at Google, then hard-delete the credential. Reset tenant sub-doc.

    Revoke-first order matters: a backup restore of MongoDB cannot resurrect
    a live credential once Google has invalidated it.
    """
    revoked = await _revoke_and_delete_existing_credential(user["tenant_id"])

    await _db().tenants.update_one(
        {"id": user["tenant_id"]},
        {"$set": {
            "integrations.google_ads": GoogleAdsIntegration.default_mongo(),
        }},
    )
    # Audit trail
    from server import log_activity
    await log_activity(
        tenant_id=user["tenant_id"], actor=user,
        action="integration.google_ads.disconnected",
        target_type="integration", target_id=None,
        target_name="Google Ads",
        meta={"revoked_at_google": revoked},
    )
    return {"ok": True, "revoked_at_google": revoked}


# =====================================================================
# JOBS — GET /jobs
# =====================================================================

@router.get("/jobs")
async def google_jobs(
    limit: int = Query(10, ge=1, le=50),
    user: dict = Depends(_tenant_admin()),
):
    """Recent audience_sync_jobs for the tenant (spec §6.1 last-10 summary)."""
    cursor = _db().audience_sync_jobs.find(
        {"tenant_id": user["tenant_id"], "provider": PROVIDER},
        {"_id": 0},
    ).sort("created_at", -1).limit(limit)
    return await cursor.to_list(limit)


# =====================================================================
# RECONCILIATION REPORT CARD (spec: Enterprise trust-visibility)
# =====================================================================

@router.get("/reconciliation-summary")
async def reconciliation_summary(user: dict = Depends(_tenant_admin())):
    """Last 3 reconciliation runs for the tenant + per-run failure counts.

    Strict tenant isolation: the tenant_id comes from the JWT (never a
    client-supplied header). One agency cannot enumerate another agency's
    reconciliation history.
    """
    db = _db()
    tenant_id = user["tenant_id"]

    # Last 3 runs — newest first
    runs = await (
        db.reconciliation_runs
        .find({"tenant_id": tenant_id, "provider": PROVIDER}, {"_id": 0})
        .sort("ran_at", -1)
        .limit(3)
        .to_list(3)
    )

    # For each run, count dead-letter jobs that were CREATED between this run
    # and the next-newer run (or now if this is the newest). Reconciliation
    # buffers → jobs, so dead-letter jobs are the failure mode we surface.
    enriched = []
    # runs[0] is newest; runs[-1] is oldest of the 3
    for idx, run in enumerate(runs):
        window_start = run["ran_at"]
        window_end = runs[idx - 1]["ran_at"] if idx > 0 else datetime.now(timezone.utc).isoformat()
        dead_letter = await db.audience_sync_jobs.count_documents({
            "tenant_id": tenant_id,
            "provider": PROVIDER,
            "trigger": "reconciliation",
            "status": "dead_letter",
            "created_at": {"$gte": window_start, "$lt": window_end},
        })
        enriched.append({
            "run_id": run["id"],
            "run_timestamp": run["ran_at"],
            "triggered_by": run.get("triggered_by", "scheduled"),
            "status": run.get("status", "success"),
            "add_buffered_count": run.get("add_buffered_count", 0),
            "remove_buffered_count": run.get("remove_buffered_count", 0),
            "dead_letter_count": dead_letter,
            "duration_ms": run.get("duration_ms"),
            "error_note": run.get("error_note"),
        })

    # Overall automation health signal: green if latest run within 30h and
    # no dead-letter jobs at all in the window; amber if runs are stale or
    # any dead-letter; red only if no runs ever OR latest run failed hard.
    health: dict[str, object] = {"state": "unknown", "label": "No runs yet"}
    if runs:
        latest = enriched[0]
        latest_dt = datetime.fromisoformat(latest["run_timestamp"])
        age_hours = (datetime.now(timezone.utc) - latest_dt).total_seconds() / 3600
        if latest["status"] == "failed":
            health = {"state": "error", "label": "Last run failed"}
        elif age_hours > 30:
            health = {"state": "warning", "label": "Reconciliation overdue"}
        elif any(r["dead_letter_count"] > 0 for r in enriched):
            health = {"state": "warning", "label": "Sync errors in recent runs"}
        else:
            health = {"state": "active", "label": "Automation Health: Active"}

    return {"health": health, "runs": enriched, "count": len(enriched)}


@router.post("/trigger-resync")
async def trigger_resync(user: dict = Depends(_tenant_admin())):
    """Manual override: run a full reconciliation right now (no 24h cooldown).

    Runs synchronously (fast — pure DB queries + buffer writes; no outbound
    HTTP). Returns the fresh summary of the new run so the UI can update
    the table immediately without a follow-up round-trip.
    """
    db = _db()
    tenant_id = user["tenant_id"]

    from .reconciliation import reconcile_tenant

    result = await reconcile_tenant(db, tenant_id, triggered_by="manual")
    if result.get("skipped"):
        raise HTTPException(400, f"Cannot trigger re-sync: {result['skipped']}")

    # Audit trail — manual re-sync is a compliance-visible action
    try:
        from server import log_activity
        await log_activity(
            tenant_id=tenant_id, actor=user,
            action="integration.google_ads.resync_triggered",
            target_type="integration", target_id=None,
            target_name="Google Ads",
            meta={
                "add_buffered": result.get("buffered_add", 0),
                "remove_buffered": result.get("buffered_remove", 0),
                "status": result.get("status", "success"),
            },
        )
    except Exception:  # noqa: BLE001
        logger.exception("audit log for resync failed (non-fatal)")

    return {
        "ok": True,
        "run_id": result["run_id"],
        "status": result.get("status", "success"),
        "add_buffered": result.get("buffered_add", 0),
        "remove_buffered": result.get("buffered_remove", 0),
    }


# =====================================================================
# Internal helpers
# =====================================================================

async def _set_last_error(tenant_id: str, code: str, message_safe: str) -> None:
    err = GoogleAdsLastError(
        code=code,
        message_safe=message_safe,
        at=datetime.now(timezone.utc).isoformat(),
    ).model_dump()
    await _db().tenants.update_one(
        {"id": tenant_id},
        {"$set": {
            "integrations.google_ads.last_error": err,
            "integrations.google_ads.connection_status": "error",
        }},
    )


async def _revoke_and_delete_existing_credential(tenant_id: str) -> bool:
    """Revoke the tenant's current Google refresh token at Google, then delete.

    Returns True if a revoke round-trip succeeded (or no credential existed).
    False if credential existed but revoke call failed (we still delete
    locally — the token will expire in 6 months regardless).
    """
    db = _db()
    cred = await db.integration_credentials.find_one({"tenant_id": tenant_id, "provider": PROVIDER})
    if not cred:
        return True

    revoked = False
    try:
        plaintext = _vault().decrypt(cred, tenant_id=tenant_id, provider=PROVIDER)
        revoked = await revoke_refresh_token(plaintext)
    except VaultAuthenticationError:
        logger.warning("Could not decrypt credential for revoke (tenant=%s)", tenant_id)
    except Exception:  # noqa: BLE001
        logger.exception("Unexpected error during revoke")

    await db.integration_credentials.delete_one({"tenant_id": tenant_id, "provider": PROVIDER})
    return revoked
