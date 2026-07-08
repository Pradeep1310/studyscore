"""End-to-end OAuth flow tests.

State sign → verify → consume; replay/tamper/expiry rejection;
mocked token exchange; per-tenant vault encryption.
"""
import asyncio
import json
import os
import time as _time_mod
from unittest.mock import patch

import httpx
import pytest

# Env must be set before importing the modules under test.
# NOTE: we use hard assignment (not setdefault) because another test file
# in the suite (test_enterprise_compliance) calls load_dotenv() earlier
# which populates os.environ from the real .env — that would otherwise
# leak CHANGE_ME placeholder values into these unit tests.
os.environ["STATE_SIGNING_KEY"] = "aa" * 32
os.environ["GOOGLE_OAUTH_CLIENT_ID"] = "test-client-id"
os.environ["GOOGLE_OAUTH_CLIENT_SECRET"] = "test-client-secret"
os.environ["GOOGLE_OAUTH_REDIRECT_URI"] = "http://example.test/api/integrations/google/callback"
os.environ["GOOGLE_DM_SCOPE"] = "https://www.googleapis.com/auth/datamanager"
os.environ.setdefault("TOKEN_ENC_KEYS", '{"1":"' + "aa" * 32 + '"}')
os.environ.setdefault("TOKEN_ENC_KEY_ACTIVE", "1")
os.environ.setdefault("MONGO_URL", os.environ.get("MONGO_URL", "mongodb://localhost:27017"))

from integrations.google_ads import oauth  # noqa: E402
from integrations.security.token_vault import (  # noqa: E402
    TokenVault,
    VaultAuthenticationError,
)

TENANT = "tenant-e2e"
USER = "user-e2e"
TEST_DB_NAME = os.environ.get("DB_NAME", "test_database") + "_oauth_test"


def _fresh_db():
    """Return a Motor DB handle bound to the CURRENT event loop.
    MUST be called inside the coroutine being run by asyncio.run().
    """
    from motor.motor_asyncio import AsyncIOMotorClient
    return AsyncIOMotorClient(os.environ["MONGO_URL"])[TEST_DB_NAME]


async def _wipe(db):
    await db.oauth_states.delete_many({})
    await db.integration_credentials.delete_many({})


def _run(coro):
    return asyncio.run(coro)


# ---------------------- STATE lifecycle ----------------------

def test_sign_and_verify_state_happy_path():
    async def go():
        db = _fresh_db()
        await _wipe(db)
        state = await oauth.sign_state(db, TENANT, USER)
        assert "." in state
        ctx = await oauth.verify_and_consume_state(db, state)
        assert ctx.tenant_id == TENANT
        assert ctx.user_id == USER
    _run(go())


def test_state_is_single_use():
    """Replay protection — second verify of the same state fails."""
    async def go():
        db = _fresh_db()
        await _wipe(db)
        state = await oauth.sign_state(db, TENANT, USER)
        await oauth.verify_and_consume_state(db, state)          # 1st OK
        with pytest.raises(ValueError):
            await oauth.verify_and_consume_state(db, state)      # 2nd rejected
    _run(go())


def test_state_signature_tampering_rejected():
    async def go():
        db = _fresh_db()
        await _wipe(db)
        state = await oauth.sign_state(db, TENANT, USER)
        payload, sig = state.split(".", 1)
        tampered = payload + "." + sig[:-1] + ("A" if sig[-1] != "A" else "B")
        with pytest.raises(ValueError):
            await oauth.verify_and_consume_state(db, tampered)
    _run(go())


def test_state_missing_or_malformed_rejected():
    async def go():
        db = _fresh_db()
        for bad in [None, "", "no-dot-here", ".", "onlypayload.", ".onlysig"]:
            with pytest.raises(ValueError):
                await oauth.verify_and_consume_state(db, bad)
    _run(go())


def test_state_expired_rejected():
    """Patch time.time inside the oauth module so exp check fails."""
    async def go():
        db = _fresh_db()
        await _wipe(db)
        state = await oauth.sign_state(db, TENANT, USER)
        real = _time_mod.time
        # oauth.py does `import time` — so oauth.time.time is what we patch.
        with patch.object(oauth.time, "time", lambda: real() + 3600):
            with pytest.raises(ValueError):
                await oauth.verify_and_consume_state(db, state)
    _run(go())


def test_state_signed_for_different_tenant_is_rejected():
    """Attacker with DB-write swaps nonce doc's tenant_id → verify must reject."""
    async def go():
        db = _fresh_db()
        await _wipe(db)
        state = await oauth.sign_state(db, TENANT, USER)
        payload_b64, _ = state.split(".", 1)
        payload = json.loads(oauth._b64url_decode(payload_b64))
        await db.oauth_states.update_one(
            {"nonce": payload["n"]},
            {"$set": {"tenant_id": "tenant-OTHER"}},
        )
        with pytest.raises(ValueError):
            await oauth.verify_and_consume_state(db, state)
    _run(go())


# ---------------------- AUTH URL ----------------------

def test_authorization_url_contains_required_params():
    url = oauth.build_authorization_url("STATE_ABC")
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "access_type=offline" in url
    assert "prompt=consent" in url
    assert "state=STATE_ABC" in url
    assert "client_id=test-client-id" in url
    assert "openid" in url
    assert "email" in url
    assert "datamanager" in url


# ---------------------- EXCHANGE + REVOKE (mocked) ----------------------

def test_exchange_code_posts_correct_payload():
    captured = {}

    async def fake_post(self, url, data=None, **kwargs):  # noqa: ANN001
        captured["url"] = url
        captured["data"] = data
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "access_token": "ya29.fake",
                "refresh_token": "1//fake-refresh",
                "id_token": "hdr.eyJlbWFpbCI6InVzZXJAZXhhbXBsZS5jb20ifQ.sig",
                "expires_in": 3600,
                "token_type": "Bearer",
            },
        )

    async def go():
        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            result = await oauth.exchange_code("test_code_xyz")
        assert result["refresh_token"] == "1//fake-refresh"
        assert captured["url"] == "https://oauth2.googleapis.com/token"
        assert captured["data"]["grant_type"] == "authorization_code"
        assert captured["data"]["code"] == "test_code_xyz"

    _run(go())


def test_extract_email_from_id_token():
    good = "hdr.eyJlbWFpbCI6InVzZXJAZXhhbXBsZS5jb20ifQ.sig"
    assert oauth.extract_email_from_id_token(good) == "user@example.com"
    assert oauth.extract_email_from_id_token(None) is None
    assert oauth.extract_email_from_id_token("garbage") is None


def test_revoke_never_raises():
    async def fake_post(self, url, data=None, **kwargs):  # noqa: ANN001
        raise httpx.ConnectError("network down")

    async def go():
        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            result = await oauth.revoke_refresh_token("any-token")
        assert result is False

    _run(go())


# ---------------------- VAULT INTEGRATION ----------------------

def test_vault_encrypts_refresh_token_per_tenant():
    v = TokenVault.from_env()
    r1 = v.encrypt("refresh-abc", "tenantA", "google_ads")
    r2 = v.encrypt("refresh-abc", "tenantB", "google_ads")
    assert r1["ciphertext"] != r2["ciphertext"]
    with pytest.raises(VaultAuthenticationError):
        v.decrypt(r1, "tenantB", "google_ads")
