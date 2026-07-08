"""Google Data Manager API client — access token minting + ingest/remove.

Spec references:
    §5.4 — runtime access token minting (short-lived, cached ~50 min per tenant)
    §5.5 — invalid_grant → reauth_required disconnect protocol
    §8.4 — request construction (`compositeData` wrapper, per-member consent,
           ToS assertion, `encoding: HEX`, `validateOnly` flag)
    §11.1 — error taxonomy classification (partly in this module, partly in worker)

This module does NOT touch the vault directly; the caller passes the
decrypted refresh_token as an argument to `mint_access_token`. That way
the token vault stays the ONLY code with vault-access rights.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

import httpx

logger = logging.getLogger("erp.integrations.google_ads.datamanager")

# ---- Constants -----------------------------------------------------

DM_API_BASE = os.environ.get("GOOGLE_DM_API_BASE", "https://datamanager.googleapis.com/v1")
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"

# Access tokens live ~1h. Cache for 50min to always have a safety margin.
ACCESS_TOKEN_TTL_SECONDS = 50 * 60


# ---- Exceptions ----------------------------------------------------

class ReauthRequired(Exception):
    """Raised when the refresh token has been revoked / expired.

    The worker translates this into a `skipped_reauth` job status and
    flips the tenant to `reauth_required` (spec §11.2).
    """


class DataManagerError(Exception):
    """Generic Data Manager error. `retry_class` drives the worker's
    retry policy — matches the classification table in spec §11.1.
    """
    def __init__(
        self,
        message: str,
        retry_class: Literal[
            "RETRY_ONCE", "RETRY_SHORT", "RETRY_LONG",
            "AUTH_TERMINAL", "CONFIG_TERMINAL", "DATA_TERMINAL",
        ],
        code: str,
        message_safe: str,
        retry_after: Optional[float] = None,
        google_request_id: Optional[str] = None,
    ):
        super().__init__(message)
        self.retry_class = retry_class
        self.code = code
        self.message_safe = message_safe
        self.retry_after = retry_after
        self.google_request_id = google_request_id

    def safe_record(self) -> dict:
        return {
            "code": self.code,
            "retry_class": self.retry_class,
            "message_safe": self.message_safe,
            "google_request_id": self.google_request_id,
        }


# ---- Access token minting + cache ---------------------------------

@dataclass
class _CachedToken:
    token: str
    expires_at: float                    # UNIX seconds


class _TokenCache:
    """Per-tenant in-memory access-token cache. Never persisted."""
    def __init__(self):
        self._store: dict[str, _CachedToken] = {}

    def get(self, tenant_id: str) -> Optional[str]:
        item = self._store.get(tenant_id)
        if item and item.expires_at > time.time():
            return item.token
        return None

    def put(self, tenant_id: str, token: str, ttl: int = ACCESS_TOKEN_TTL_SECONDS) -> None:
        self._store[tenant_id] = _CachedToken(token=token, expires_at=time.time() + ttl)

    def invalidate(self, tenant_id: str) -> None:
        self._store.pop(tenant_id, None)


access_token_cache = _TokenCache()


async def mint_access_token(refresh_token: str, tenant_id: str) -> str:
    """Trade the refresh token for a short-lived access token.

    Uses the per-tenant cache; only round-trips to Google when needed.
    On `invalid_grant` (revoked / expired refresh token), raises
    `ReauthRequired` — the worker translates this into the disconnect
    protocol (§11.2).
    """
    cached = access_token_cache.get(tenant_id)
    if cached:
        return cached

    data = {
        "client_id": os.environ["GOOGLE_OAUTH_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_OAUTH_CLIENT_SECRET"],
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(GOOGLE_TOKEN_URL, data=data)

    if resp.status_code == 400:
        body = _safe_json(resp)
        if body.get("error") == "invalid_grant":
            logger.info("invalid_grant on token refresh; tenant will be marked reauth_required (tenant=%s)", tenant_id)
            raise ReauthRequired()
    if resp.status_code >= 400:
        # Do NOT include the response body in the log — could leak tokens
        logger.warning("Access token mint failed status=%s tenant=%s", resp.status_code, tenant_id)
        raise DataManagerError(
            f"token mint failed with {resp.status_code}",
            retry_class="RETRY_SHORT",
            code="GOOGLE_TOKEN_MINT_FAILED",
            message_safe="Google token exchange temporarily failed. Will retry.",
        )

    body = resp.json()
    access = body.get("access_token")
    if not access:
        raise DataManagerError(
            "token exchange returned no access_token",
            retry_class="RETRY_SHORT",
            code="GOOGLE_TOKEN_MINT_EMPTY",
            message_safe="Google returned an unexpected token response. Will retry.",
        )
    access_token_cache.put(tenant_id, access, ttl=min(int(body.get("expires_in", 3600)) - 60, ACCESS_TOKEN_TTL_SECONDS))
    return access


def _safe_json(resp: httpx.Response) -> dict:
    try:
        return resp.json()
    except Exception:  # noqa: BLE001
        return {}


# ---- Payload construction (§8.4) ---------------------------------

@dataclass
class TenantAdsConfig:
    """Minimal shape the payload builder needs from the tenant sub-doc."""
    tenant_id: str
    google_customer_id: str        # operating account
    login_account_id: Optional[str]  # MCC (if applicable)
    user_list_id: str
    tos_confirmed: bool


def _dest_object(cfg: TenantAdsConfig) -> dict:
    d: dict[str, Any] = {
        "reference": "primary",
        "operatingAccount": {
            "product": "GOOGLE_ADS",
            "accountId": cfg.google_customer_id,
        },
        "productDestinationId": cfg.user_list_id,
    }
    if cfg.login_account_id:
        d["loginAccount"] = {"product": "GOOGLE_ADS", "accountId": cfg.login_account_id}
    return d


def build_audience_members_payload(
    identifiers: list[tuple[str, "object"]],   # (student_id, HashedIdentifier) — object to avoid circular import
    cfg: TenantAdsConfig,
    validate_only: bool = False,
) -> dict:
    """Compose the `audienceMembers:ingest` / `:remove` body (§8.4).

    Each row is wrapped in `compositeData.userData.userIdentifiers[]`. Consent
    is always granted here because the caller only reaches this function
    with records that already passed the consent hard-filter in §10.

    NOTE: field names below MUST be transcribed from the API reference at
    build time (spec §16 items V2, V3). We use the documented shape as of
    early 2026 and mark this a verify-point.
    """
    members: list[dict] = []
    for _sid, hi in identifiers:
        user_identifiers: list[dict] = []
        if getattr(hi, "email_sha256", None):
            user_identifiers.append({"emailAddress": hi.email_sha256})
        if getattr(hi, "phone_sha256", None):
            user_identifiers.append({"phoneNumber": hi.phone_sha256})
        if not user_identifiers:
            continue
        members.append({
            "consent": {
                "adUserData": "CONSENT_GRANTED",
                "adPersonalization": "CONSENT_GRANTED",
            },
            "compositeData": {
                "userData": {
                    "userIdentifiers": user_identifiers,
                },
            },
        })

    body: dict[str, Any] = {
        "destinations": [_dest_object(cfg)],
        "audienceMembers": members,
        "encoding": "HEX",
        "validateOnly": validate_only,
    }
    if cfg.tos_confirmed:
        body["termsOfService"] = {"customerMatchTermsOfServiceStatus": "ACCEPTED"}
    return body


# ---- HTTP call ----------------------------------------------------

@dataclass
class UploadResult:
    request_id: Optional[str]
    accepted_count: int
    validate_only: bool
    raw_status: int


async def ingest_or_remove(
    op: Literal["add", "remove"],
    access_token: str,
    cfg: TenantAdsConfig,
    identifiers: list,
    validate_only: bool = False,
) -> UploadResult:
    """POST the payload to the appropriate Data Manager endpoint.

    `op` maps to the endpoint:
        add    → :ingest
        remove → :remove
    """
    method_path = "audienceMembers:ingest" if op == "add" else "audienceMembers:remove"
    url = f"{DM_API_BASE}/{method_path}"

    payload = build_audience_members_payload(identifiers, cfg, validate_only=validate_only)

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, json=payload, headers=headers)

    _classify_or_raise(resp, cfg.tenant_id)

    body = _safe_json(resp)
    return UploadResult(
        request_id=body.get("requestId") or resp.headers.get("x-goog-request-id"),
        accepted_count=len(payload["audienceMembers"]),
        validate_only=validate_only,
        raw_status=resp.status_code,
    )


def _classify_or_raise(resp: httpx.Response, tenant_id: str) -> None:
    """Turn HTTP errors into typed exceptions the worker knows how to retry.

    Log only the STATUS CODE — never the response body — because Google
    error payloads can echo back identifier fragments in `INVALID_ARGUMENT`
    details.
    """
    if 200 <= resp.status_code < 300:
        return

    # 401: access token stale → invalidate cache, worker will retry once
    if resp.status_code == 401:
        access_token_cache.invalidate(tenant_id)
        raise DataManagerError(
            "401 unauthorized on ingest",
            retry_class="RETRY_ONCE",
            code="GOOGLE_ACCESS_TOKEN_STALE",
            message_safe="Access token expired. Refreshing and retrying.",
        )

    # 403: permission / ToS / account-link problems — CONFIG_TERMINAL
    if resp.status_code == 403:
        # Try to peek at Google's `reason`; body may or may not be JSON.
        body = _safe_json(resp)
        reason = _first_error_reason(body)
        code, msg = _map_403(reason)
        raise DataManagerError(
            f"403 {reason or 'PERMISSION_DENIED'} on ingest",
            retry_class="CONFIG_TERMINAL",
            code=code,
            message_safe=msg,
            google_request_id=body.get("requestId"),
        )

    # 400: malformed request
    if resp.status_code == 400:
        raise DataManagerError(
            "400 INVALID_ARGUMENT on ingest",
            retry_class="DATA_TERMINAL",
            code="GOOGLE_INVALID_ARGUMENT",
            message_safe="Google rejected the payload shape. This job will be dead-lettered for review.",
        )

    # 429: rate limit
    if resp.status_code == 429:
        retry_after = _parse_retry_after(resp)
        raise DataManagerError(
            "429 RESOURCE_EXHAUSTED",
            retry_class="RETRY_LONG",
            code="GOOGLE_RATE_LIMITED",
            message_safe="Google is rate limiting requests. Syncing will resume automatically.",
            retry_after=retry_after,
        )

    # 5xx: transient
    if 500 <= resp.status_code < 600:
        raise DataManagerError(
            f"{resp.status_code} server error",
            retry_class="RETRY_SHORT",
            code=f"GOOGLE_{resp.status_code}",
            message_safe="Google is temporarily unavailable. Will retry shortly.",
        )

    # Anything else — surface as short retry
    raise DataManagerError(
        f"unexpected status {resp.status_code}",
        retry_class="RETRY_SHORT",
        code="GOOGLE_UNEXPECTED",
        message_safe="Unexpected response from Google. Will retry.",
    )


def _first_error_reason(body: dict) -> Optional[str]:
    """Extract a documented `reason` string from a Google error body.

    Google returns shapes like:
        {"error": {"code":403, "message":"...", "status":"PERMISSION_DENIED",
                   "details":[{"@type":"...ErrorInfo","reason":"..."}]}}
    """
    err = body.get("error")
    if not isinstance(err, dict):
        return None
    for detail in err.get("details") or []:
        if isinstance(detail, dict) and detail.get("reason"):
            return detail["reason"]
    return err.get("status")


def _map_403(reason: Optional[str]) -> tuple[str, str]:
    """Map documented 403 reasons to internal code + tenant-facing message."""
    if not reason:
        return ("GOOGLE_PERMISSION_DENIED",
                "The connected Google account cannot manage this Ads account. "
                "If you access it through a manager (MCC) account, add the manager ID under Advanced settings.")
    r = reason.upper()
    if "TOS" in r or "TERMS" in r:
        return ("GOOGLE_TOS_NOT_ACCEPTED",
                "Your Google Ads account has not accepted the Customer Match Terms of Service. "
                "Accept them in Google Ads, then validate again.")
    if "NOT_FOUND" in r or "LIST" in r:
        return ("GOOGLE_LIST_NOT_FOUND",
                "Audience list not found on this account. Check the list ID, or create a "
                "Customer Match list in Google Ads first.")
    return ("GOOGLE_PERMISSION_DENIED",
            "The connected Google account cannot manage this Ads account. "
            "Add the manager (MCC) account ID under Advanced settings if applicable.")


def _parse_retry_after(resp: httpx.Response) -> Optional[float]:
    """Read Retry-After header if present. Returns None on parse failure."""
    ra = resp.headers.get("retry-after")
    if not ra:
        return None
    try:
        return float(ra)
    except ValueError:
        return None
