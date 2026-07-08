"""Meta OAuth 2.0 helpers — state signing, code exchange, token operations.

Mirrors the Google Ads OAuth flow with the security-critical primitives:
    build_authorization_url()   Compose Facebook login URL for the correct scopes.
    sign_state()                HMAC-SHA256 signed single-use CSRF token.
    verify_and_consume_state()  Constant-time verify + atomic single-use flip.
    exchange_code()             POST /oauth/access_token — short-lived token.
    exchange_for_long_lived()   POST /oauth/access_token with fb_exchange_token grant.
    debug_token()               Best-effort inspection (email, expiry).

Facebook's Marketing API does NOT issue "refresh tokens" — instead you exchange
a short-lived user access token for a long-lived one (~60 days). We store the
long-lived token in the same encrypted vault, and reauth is required when it
expires or is invalidated. That's the AUTH_TERMINAL path in the worker.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlencode

import httpx
from motor.motor_asyncio import AsyncIOMotorDatabase

logger = logging.getLogger("erp.integrations.meta_ads.oauth")

# ---- Endpoint constants (Meta Graph API v18) -------------------------
META_GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v18.0")
META_AUTH_URL = f"https://www.facebook.com/{META_GRAPH_VERSION}/dialog/oauth"
META_TOKEN_URL = f"https://graph.facebook.com/{META_GRAPH_VERSION}/oauth/access_token"
META_DEBUG_URL = f"https://graph.facebook.com/{META_GRAPH_VERSION}/debug_token"
META_ME_URL = f"https://graph.facebook.com/{META_GRAPH_VERSION}/me"

STATE_TTL_SECONDS = 600   # Mirror Google's 10-minute expiry


# ---- Config accessors ------------------------------------------------

def _cfg(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(f"Missing required env var: {name}")
    return v


def _state_signing_key() -> bytes:
    # Reuse the same signing key as Google — its purpose is server-only HMAC.
    return bytes.fromhex(_cfg("STATE_SIGNING_KEY"))


def _client_id() -> str:
    return _cfg("META_OAUTH_CLIENT_ID")


def _client_secret() -> str:
    return _cfg("META_OAUTH_CLIENT_SECRET")


def _redirect_uri() -> str:
    return _cfg("META_OAUTH_REDIRECT_URI")


def _scope() -> str:
    # ads_management is the umbrella scope for reading + updating Custom
    # Audiences. business_management + email round out the display metadata.
    return os.environ.get(
        "META_OAUTH_SCOPE",
        "ads_management,business_management,email",
    )


# =====================================================================
# STATE — HMAC-signed single-use CSRF/tenant-binding token
# =====================================================================

@dataclass
class StateContext:
    tenant_id: str
    user_id: str
    nonce: str


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    padding = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + padding)


async def sign_state(db: AsyncIOMotorDatabase, tenant_id: str, user_id: str) -> str:
    """Insert a single-use nonce doc and return the HMAC-signed state string."""
    nonce = secrets.token_urlsafe(24)

    from datetime import datetime, timezone
    await db.oauth_states.insert_one({
        "nonce": nonce,
        "tenant_id": tenant_id,
        "user_id": user_id,
        "provider": "meta_ads",
        "used": False,
        "created_at": datetime.now(timezone.utc),
    })

    payload = {
        "t": tenant_id,
        "u": user_id,
        "n": nonce,
        "exp": int(time.time()) + STATE_TTL_SECONDS,
    }
    payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    sig = hmac.new(_state_signing_key(), payload_json, hashlib.sha256).digest()
    return f"{_b64url_encode(payload_json)}.{_b64url_encode(sig)}"


async def verify_and_consume_state(db: AsyncIOMotorDatabase, state: Optional[str]) -> StateContext:
    """Verify signature + expiry + atomically flip used→true. Raise on any failure."""
    if not state or "." not in state:
        raise ValueError("Invalid state")

    payload_b64, sig_b64 = state.split(".", 1)
    try:
        payload_json = _b64url_decode(payload_b64)
        given_sig = _b64url_decode(sig_b64)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Invalid state") from exc

    expected_sig = hmac.new(_state_signing_key(), payload_json, hashlib.sha256).digest()
    if not hmac.compare_digest(given_sig, expected_sig):
        raise ValueError("Invalid state")

    try:
        payload = json.loads(payload_json)
        tenant_id = payload["t"]
        user_id = payload["u"]
        nonce = payload["n"]
        exp = int(payload["exp"])
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Invalid state") from exc

    if exp < int(time.time()):
        raise ValueError("Invalid state")

    doc = await db.oauth_states.find_one_and_update(
        {
            "nonce": nonce,
            "used": False,
            "tenant_id": tenant_id,
            "user_id": user_id,
        },
        {"$set": {"used": True}},
    )
    if not doc:
        raise ValueError("Invalid state")

    return StateContext(tenant_id=tenant_id, user_id=user_id, nonce=nonce)


# =====================================================================
# AUTH URL construction
# =====================================================================

def build_authorization_url(state: str) -> str:
    """Full Meta authorization URL for the ads_management scope."""
    params = {
        "client_id": _client_id(),
        "redirect_uri": _redirect_uri(),
        "response_type": "code",
        "scope": _scope(),
        "state": state,
    }
    return f"{META_AUTH_URL}?{urlencode(params)}"


# =====================================================================
# CODE EXCHANGE + LONG-LIVED
# =====================================================================

async def exchange_code(code: str) -> dict:
    """POST /oauth/access_token to get a short-lived user token.

    Returns the parsed JSON (includes `access_token` and typically `expires_in`).
    Raises httpx.HTTPStatusError on non-2xx.
    """
    params = {
        "code": code,
        "client_id": _client_id(),
        "client_secret": _client_secret(),
        "redirect_uri": _redirect_uri(),
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(META_TOKEN_URL, params=params)
    if resp.status_code >= 400:
        logger.warning("Meta token exchange failed with status %s", resp.status_code)
    resp.raise_for_status()
    return resp.json()


async def exchange_for_long_lived(short_lived_token: str) -> dict:
    """Trade a short-lived user token for a long-lived (~60d) one.

    Meta's flavour of "refresh" — subsequent refreshes require an active
    session, so we treat the 60d clock as authoritative.
    """
    params = {
        "grant_type": "fb_exchange_token",
        "client_id": _client_id(),
        "client_secret": _client_secret(),
        "fb_exchange_token": short_lived_token,
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(META_TOKEN_URL, params=params)
    if resp.status_code >= 400:
        logger.warning("Meta long-lived exchange failed with status %s", resp.status_code)
    resp.raise_for_status()
    return resp.json()


async def debug_token(input_token: str) -> Optional[dict]:
    """Inspect the token — returns Meta's debug metadata or None on failure.

    Never raises — used to surface an expiry timestamp + connected user id in the UI.
    """
    try:
        app_access = f"{_client_id()}|{_client_secret()}"
        params = {"input_token": input_token, "access_token": app_access}
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(META_DEBUG_URL, params=params)
        if resp.status_code >= 400:
            return None
        return resp.json().get("data")
    except Exception:  # noqa: BLE001
        logger.exception("debug_token failed (non-fatal)")
        return None


async def fetch_email(access_token: str) -> Optional[str]:
    """Best-effort — fetch the connected user's email for display in the UI."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(META_ME_URL, params={"access_token": access_token, "fields": "email,name"})
        if resp.status_code >= 400:
            return None
        return resp.json().get("email")
    except Exception:  # noqa: BLE001
        return None


async def revoke_access_token(access_token: str) -> bool:
    """Best-effort revoke. Meta uses DELETE /me/permissions.

    Never raises — used in disconnect + revoke-before-overwrite flows.
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.delete(
                f"https://graph.facebook.com/{META_GRAPH_VERSION}/me/permissions",
                params={"access_token": access_token},
            )
        return 200 <= resp.status_code < 300
    except Exception:
        logger.exception("Meta revoke request failed (non-fatal)")
        return False
