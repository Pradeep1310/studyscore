"""Google OAuth 2.0 helpers — state signing, code exchange, revocation.

Implements the security-critical primitives called by routes.py:

    build_authorization_url()   Compose the Google auth URL with access_type=offline + prompt=consent
    sign_state()                HMAC-SHA256 signed single-use CSRF token (§5.2)
    verify_and_consume_state()  Constant-time verify + atomic single-use flip
    exchange_code()             POST oauth2.googleapis.com/token
    revoke_refresh_token()      POST oauth2.googleapis.com/revoke  (Section 4.3 rule 3)

Callable code only; no FastAPI decorators.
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

logger = logging.getLogger("erp.integrations.google_ads.oauth")

# ---- Endpoint constants (per spec §5.1) ------------------------------
# NOTE: The original draft pointed at "https://google.com" which is WRONG.
# The correct authorization endpoint is below.
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"

STATE_TTL_SECONDS = 600   # 10-minute expiry per spec §5.2


# ---- Config accessors ------------------------------------------------

def _cfg(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(f"Missing required env var: {name}")
    return v


def _state_signing_key() -> bytes:
    return bytes.fromhex(_cfg("STATE_SIGNING_KEY"))


def _client_id() -> str:
    return _cfg("GOOGLE_OAUTH_CLIENT_ID")


def _client_secret() -> str:
    return _cfg("GOOGLE_OAUTH_CLIENT_SECRET")


def _redirect_uri() -> str:
    return _cfg("GOOGLE_OAUTH_REDIRECT_URI")


def _scope() -> str:
    # `openid email` allows us to display the connected account email in the UI.
    # The Data Manager scope string must be transcribed from the quickstart at
    # build time (§16 V1); we default to a documented placeholder.
    dm_scope = os.environ.get("GOOGLE_DM_SCOPE", "https://www.googleapis.com/auth/datamanager")
    return f"openid email {dm_scope}"


# =====================================================================
# STATE — HMAC-signed single-use CSRF/tenant-binding token (spec §5.2)
# =====================================================================

@dataclass
class StateContext:
    """Parsed + verified state token."""
    tenant_id: str
    user_id: str
    nonce: str


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    padding = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + padding)


async def sign_state(db: AsyncIOMotorDatabase, tenant_id: str, user_id: str) -> str:
    """Insert a single-use nonce doc and return the HMAC-signed state string.

    Format:  base64url(payload_json) + "." + base64url(HMAC_SHA256(key, payload_json))
    """
    nonce = secrets.token_urlsafe(24)

    # Insert BEFORE returning the state so the verify path always finds it.
    # TTL index on `created_at` (600s) purges expired nonces automatically.
    from datetime import datetime, timezone
    await db.oauth_states.insert_one({
        "nonce": nonce,
        "tenant_id": tenant_id,
        "user_id": user_id,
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
    """Verify signature + expiry + atomically flip used→true. Raise on any failure.

    All rejection paths return a generic `ValueError("Invalid state")` so the
    callback surfaces exactly one opaque error to the browser (no replay
    signal, no expiry signal — that helps blind attackers).
    """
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

    # ATOMIC single-use flip. A null result means already-used or expired-out
    # of the TTL index. Either way: reject.
    # ALSO cross-check that the nonce doc's tenant/user match the signed
    # payload — this closes the door on a caller forging a state with a valid
    # signature (impossible without the key) but wrong tenant.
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
# AUTH URL construction (spec §5.1)
# =====================================================================

def build_authorization_url(state: str) -> str:
    """Full Google authorization URL. access_type=offline + prompt=consent
    guarantee a refresh token is issued on every connect.
    """
    params = {
        "client_id": _client_id(),
        "redirect_uri": _redirect_uri(),
        "response_type": "code",
        "scope": _scope(),
        "access_type": "offline",   # → issues a refresh token
        "prompt": "consent",        # → forces refresh token on every connect
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


# =====================================================================
# CODE EXCHANGE + REVOKE
# =====================================================================

async def exchange_code(code: str) -> dict:
    """POST /token to exchange authorization_code for tokens.

    Returns the parsed JSON. Raises httpx.HTTPStatusError on non-2xx.
    NOTE: the raw `code` MUST NOT appear in access logs; the callback route
    strips query strings from its middleware allowlist.
    """
    data = {
        "code": code,
        "client_id": _client_id(),
        "client_secret": _client_secret(),
        "redirect_uri": _redirect_uri(),
        "grant_type": "authorization_code",
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(GOOGLE_TOKEN_URL, data=data)
    if resp.status_code >= 400:
        # Log status only, not body (body can contain sensitive info)
        logger.warning("Google token exchange failed with status %s", resp.status_code)
    resp.raise_for_status()
    return resp.json()


async def revoke_refresh_token(refresh_token: str) -> bool:
    """Best-effort revocation. Returns True on 200, False otherwise.
    Never raises — used in disconnect + revoke-before-overwrite flows.
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(GOOGLE_REVOKE_URL, data={"token": refresh_token})
        return 200 <= resp.status_code < 300
    except Exception:
        logger.exception("Revoke request failed (non-fatal)")
        return False


# =====================================================================
# ID TOKEN — extract email (display only, do NOT trust for auth)
# =====================================================================

def extract_email_from_id_token(id_token: Optional[str]) -> Optional[str]:
    """Decode the JWT payload of the id_token and return the `email` claim.

    We do NOT verify the id_token signature here because:
      1. The token came directly from Google over TLS in the code-exchange
         response — the transport authenticates the source.
      2. We use `email` for display only. It never grants access.

    For higher assurance, a full JWK verify pass could be added later; kept
    lightweight in Step 2 to avoid adding google-auth as a hard dep.
    """
    if not id_token:
        return None
    try:
        _, payload_b64, _ = id_token.split(".")
        padding = "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + padding))
        email = payload.get("email")
        if isinstance(email, str) and email:
            return email.lower()
    except Exception:  # noqa: BLE001
        logger.warning("Could not extract email from id_token")
    return None
