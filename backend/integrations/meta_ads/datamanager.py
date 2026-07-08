"""Meta Custom Audience API client — token verification + user add/remove.

Endpoints:
    POST   https://graph.facebook.com/v18.0/{audience-id}/users
    DELETE https://graph.facebook.com/v18.0/{audience-id}/users

Both accept a `payload` parameter shaped like:
    {"schema": ["EMAIL_SHA256", "PHONE_SHA256"],
     "data": [[hashed_email, hashed_phone], ["", hashed_phone], ...]}
Empty strings are how Meta represents "we don't have this identifier for this row."

The access token embedded here is the LONG-LIVED user access token stored
in the vault. Unlike Google, Meta does not use per-request access token
refresh — the long-lived token IS the credential. When it expires or is
revoked the caller raises ReauthRequired and the worker flips the tenant
to `reauth_required`.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Literal, Optional

import httpx

logger = logging.getLogger("erp.integrations.meta_ads.datamanager")

META_GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v18.0")
META_GRAPH_BASE = f"https://graph.facebook.com/{META_GRAPH_VERSION}"


# ---- Exceptions ---------------------------------------------------

class ReauthRequired(Exception):
    """Long-lived token expired / invalidated. Worker will flip tenant to reauth."""


class MetaError(Exception):
    """Structured error carrying retry_class + safe display message."""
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
        meta_trace_id: Optional[str] = None,
    ):
        super().__init__(message)
        self.retry_class = retry_class
        self.code = code
        self.message_safe = message_safe
        self.retry_after = retry_after
        self.meta_trace_id = meta_trace_id

    def safe_record(self) -> dict:
        return {
            "code": self.code,
            "retry_class": self.retry_class,
            "message_safe": self.message_safe,
            "meta_trace_id": self.meta_trace_id,
        }


# ---- Config -------------------------------------------------------

@dataclass
class TenantMetaConfig:
    tenant_id: str
    ad_account_id: str          # numeric only; `act_` prefix added at call time
    custom_audience_id: str     # numeric only
    business_id: Optional[str]
    tos_confirmed: bool


# ---- Payload construction ----------------------------------------

def build_users_payload(identifiers: list) -> dict:
    """Compose the {schema, data} body for /users add/remove.

    Each row aligns to the schema. When only an email or only a phone is
    available for a student, we drop the missing slot with an empty string
    per Meta's documented convention.
    """
    schema = ["EMAIL_SHA256", "PHONE_SHA256"]
    data: list[list[str]] = []
    for _sid, hi in identifiers:
        email_hash = getattr(hi, "email_sha256", None) or ""
        phone_hash = getattr(hi, "phone_sha256", None) or ""
        if not email_hash and not phone_hash:
            continue
        data.append([email_hash, phone_hash])
    return {"schema": schema, "data": data}


# ---- HTTP -------------------------------------------------------

@dataclass
class UploadResult:
    request_id: Optional[str]
    accepted_count: int
    raw_status: int


async def add_or_remove_users(
    op: Literal["add", "remove"],
    access_token: str,
    cfg: TenantMetaConfig,
    identifiers: list,
) -> UploadResult:
    """Add or remove users on the Custom Audience.

    Meta's docs recommend at most 5,000 per call — our flusher already caps
    at 2,000 members so we're comfortably under that.
    """
    if not cfg.custom_audience_id:
        raise MetaError(
            "custom_audience_id missing",
            retry_class="CONFIG_TERMINAL",
            code="META_LIST_NOT_CONFIGURED",
            message_safe="Meta Custom Audience is not configured for this workspace.",
        )

    url = f"{META_GRAPH_BASE}/{cfg.custom_audience_id}/users"
    payload = build_users_payload(identifiers)

    # Empty payload → no-op (job still succeeds; nothing to send).
    if not payload["data"]:
        return UploadResult(request_id=None, accepted_count=0, raw_status=200)

    # `payload` is passed as a form field per Meta convention (still JSON encoded)
    import json as _json
    data = {"payload": _json.dumps(payload), "access_token": access_token}

    async with httpx.AsyncClient(timeout=30.0) as client:
        if op == "add":
            resp = await client.post(url, data=data)
        else:
            # Meta uses DELETE with the same body shape
            resp = await client.request("DELETE", url, data=data)

    _classify_or_raise(resp)

    body = _safe_json(resp)
    return UploadResult(
        request_id=body.get("audience_id") or body.get("request_id"),
        accepted_count=len(payload["data"]),
        raw_status=resp.status_code,
    )


def _safe_json(resp: httpx.Response) -> dict:
    try:
        return resp.json()
    except Exception:
        return {}


def _classify_or_raise(resp: httpx.Response) -> None:
    """Map Meta HTTP responses onto our retry taxonomy.

    Meta error shape:
        {"error": {"message": "...", "type": "...", "code": <int>,
                   "error_subcode": <int>, "fbtrace_id": "..."}}
    """
    if 200 <= resp.status_code < 300:
        return

    body = _safe_json(resp)
    err = body.get("error") or {}
    err_code = err.get("code")
    err_subcode = err.get("error_subcode")
    trace = err.get("fbtrace_id")

    # 401 / OAuthException / token expired → AUTH_TERMINAL (reauth needed)
    # Meta signals expired tokens via code 190 with various subcodes.
    if resp.status_code == 401 or err_code == 190:
        raise ReauthRequired()

    # 403: permission / disabled ad account / audience not found
    if resp.status_code == 403:
        # 100 + subcode 2018050 signals audience not found in some cases.
        if err_subcode in (2018050,) or "audience" in str(err.get("message", "")).lower():
            raise MetaError(
                "403 audience_not_found",
                retry_class="CONFIG_TERMINAL",
                code="META_LIST_NOT_FOUND",
                message_safe="Custom audience not found on this ad account. Check the audience ID and try again.",
                meta_trace_id=trace,
            )
        raise MetaError(
            "403 permission_denied",
            retry_class="CONFIG_TERMINAL",
            code="META_PERMISSION_DENIED",
            message_safe="The connected Meta account cannot manage this ad account. Verify roles in Business Manager.",
            meta_trace_id=trace,
        )

    # 400: invalid schema / data shape
    if resp.status_code == 400:
        raise MetaError(
            "400 invalid_argument",
            retry_class="DATA_TERMINAL",
            code="META_INVALID_ARGUMENT",
            message_safe="Meta rejected the payload shape. This batch will be dead-lettered for review.",
            meta_trace_id=trace,
        )

    # 429 / 4/1/613 subcodes: rate limit
    if resp.status_code == 429 or err_code in (4, 17, 613):
        raise MetaError(
            "429 rate_limited",
            retry_class="RETRY_LONG",
            code="META_RATE_LIMITED",
            message_safe="Meta is rate limiting requests. Syncing will resume automatically.",
            meta_trace_id=trace,
        )

    # 5xx: transient
    if 500 <= resp.status_code < 600:
        raise MetaError(
            f"{resp.status_code} server_error",
            retry_class="RETRY_SHORT",
            code=f"META_{resp.status_code}",
            message_safe="Meta is temporarily unavailable. Will retry shortly.",
            meta_trace_id=trace,
        )

    raise MetaError(
        f"unexpected status {resp.status_code}",
        retry_class="RETRY_SHORT",
        code="META_UNEXPECTED",
        message_safe="Unexpected response from Meta. Will retry.",
        meta_trace_id=trace,
    )
