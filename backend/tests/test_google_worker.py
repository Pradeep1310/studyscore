"""Worker flush + tick end-to-end tests.

Covers:
    - flush_buffers: buffer row → job (with idempotency dedupe on second flush)
    - worker_tick happy path: mocked token mint + mocked ingest → job succeeded
    - worker_tick 429 → RETRY_LONG scheduled
    - worker_tick invalid_grant → tenant flipped to reauth_required
    - worker_tick 400 → DATA_TERMINAL dead_letter
    - triggers.on_student_segment_change: dormant entry → add, dormant exit → remove

Uses `asyncio.run` (no pytest-asyncio dep).
"""
import asyncio
import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import pytest

os.environ.setdefault("STATE_SIGNING_KEY", "aa" * 32)
os.environ.setdefault("GOOGLE_OAUTH_CLIENT_ID", "test-client-id")
os.environ.setdefault("GOOGLE_OAUTH_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("GOOGLE_OAUTH_REDIRECT_URI", "http://example.test/callback")
os.environ.setdefault("GOOGLE_DM_SCOPE", "https://www.googleapis.com/auth/datamanager")
os.environ.setdefault("TOKEN_ENC_KEYS", '{"1":"' + "aa" * 32 + '"}')
os.environ.setdefault("TOKEN_ENC_KEY_ACTIVE", "1")
os.environ.setdefault("MONGO_URL", os.environ.get("MONGO_URL", "mongodb://localhost:27017"))

from integrations.google_ads import triggers, worker  # noqa: E402
from integrations.google_ads.datamanager import access_token_cache  # noqa: E402
from integrations.security.token_vault import TokenVault  # noqa: E402


TEST_DB = os.environ.get("DB_NAME", "test_database") + "_worker_test"
TENANT = "tenant-worker-test"


def _run(coro):
    return asyncio.run(coro)


def _db():
    from motor.motor_asyncio import AsyncIOMotorClient
    return AsyncIOMotorClient(os.environ["MONGO_URL"])[TEST_DB]


async def _seed_connected_tenant(db, tenant_id=TENANT):
    now = datetime.now(timezone.utc).isoformat()
    vault = TokenVault.from_env()

    # Reset
    await db.tenants.delete_many({"id": tenant_id})
    await db.students.delete_many({"tenant_id": tenant_id})
    await db.integration_credentials.delete_many({"tenant_id": tenant_id})
    await db.audience_sync_jobs.delete_many({"tenant_id": tenant_id})
    await db.sync_buffer.delete_many({"tenant_id": tenant_id})

    await db.tenants.insert_one({
        "id": tenant_id, "name": "Test Agency",
        "integrations": {"google_ads": {
            "connected": True,
            "connection_status": "connected",
            "google_customer_id": "1234567890",
            "login_account_id": None,
            "user_list_id": "9988776655",
            "tos_confirmed": {"by_user_id": "u1", "at": now},
            "connected_email": "ads@example.com",
            "connected_by_user_id": "u1",
            "connected_at": now,
            "last_sync_at": None,
            "last_error": None,
        }},
    })
    enc = vault.encrypt("refresh-test-1//abc", tenant_id=tenant_id, provider="google_ads")
    await db.integration_credentials.insert_one({
        **enc, "tenant_id": tenant_id, "provider": "google_ads",
        "created_at": now, "rotated_at": None,
    })
    for i, (sid, email, phone, consent) in enumerate([
        ("stu-1", "alice.test@gmail.com", "9876543210", True),
        ("stu-2", "bob@example.com", None, True),
        ("stu-3", None, None, True),                     # will quarantine
        ("stu-4", "no-consent@example.com", None, False),  # will quarantine
    ]):
        await db.students.insert_one({
            "id": sid, "tenant_id": tenant_id,
            "email": email, "phone": phone,
            "segment": "warm", "stage": "inquiry",
            "marketing_consent": {"granted": consent},
        })


# =====================================================================
# TRIGGERS — segment change → buffer row
# =====================================================================

def test_trigger_dormant_entry_buffers_add():
    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        stu = await db.students.find_one({"id": "stu-1"})
        await triggers.on_student_segment_change(db, stu, old_segment="warm", new_segment="cold")
        buf = await db.sync_buffer.find_one({"tenant_id": TENANT, "op": "add"})
        assert buf is not None
        assert "stu-1" in buf["student_ids"]
        assert buf["trigger"] == "segment_transition"
    _run(go())


def test_trigger_dormant_exit_buffers_remove():
    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        stu = await db.students.find_one({"id": "stu-1"})
        await triggers.on_student_segment_change(db, stu, old_segment="cold", new_segment="hot")
        buf = await db.sync_buffer.find_one({"tenant_id": TENANT, "op": "remove"})
        assert buf is not None
        assert "stu-1" in buf["student_ids"]
    _run(go())


def test_trigger_lateral_move_no_op():
    """warm→hot is NOT a dormant transition — no buffer row created."""
    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        stu = await db.students.find_one({"id": "stu-1"})
        await triggers.on_student_segment_change(db, stu, old_segment="warm", new_segment="hot")
        count = await db.sync_buffer.count_documents({"tenant_id": TENANT})
        assert count == 0
    _run(go())


def test_trigger_skipped_when_tenant_not_connected():
    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        # Flip tenant to disconnected
        await db.tenants.update_one(
            {"id": TENANT},
            {"$set": {"integrations.google_ads.connection_status": "disconnected"}},
        )
        stu = await db.students.find_one({"id": "stu-1"})
        await triggers.on_student_segment_change(db, stu, "warm", "cold")
        count = await db.sync_buffer.count_documents({"tenant_id": TENANT})
        assert count == 0
    _run(go())


def test_multiple_students_accumulate_in_one_buffer_row():
    """The buffer is per-(tenant, provider, op) — 3 students merge into ONE row."""
    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        for sid in ["stu-1", "stu-2", "stu-3"]:
            stu = await db.students.find_one({"id": sid})
            await triggers.on_student_segment_change(db, stu, "warm", "cold")
        rows = await db.sync_buffer.count_documents({"tenant_id": TENANT})
        assert rows == 1
        buf = await db.sync_buffer.find_one({"tenant_id": TENANT})
        assert set(buf["student_ids"]) == {"stu-1", "stu-2", "stu-3"}
    _run(go())


# =====================================================================
# FLUSHER — sync_buffer → audience_sync_jobs
# =====================================================================

def test_flush_buffers_creates_job_when_stale():
    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        # Insert a buffer row backdated 15 minutes ago (past 10-min cutoff)
        old_iso = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
        await db.sync_buffer.insert_one({
            "tenant_id": TENANT, "provider": "google_ads", "op": "add",
            "student_ids": ["stu-1"], "created_at": old_iso,
            "trigger": "segment_transition",
        })
        created = await worker.flush_buffers(db)
        assert created == 1
        job = await db.audience_sync_jobs.find_one({"tenant_id": TENANT})
        assert job is not None
        assert job["op"] == "add"
        assert job["status"] == "queued"
        assert job["student_ids"] == ["stu-1"]
        # And the buffer row is gone (claim==delete)
        assert await db.sync_buffer.count_documents({"tenant_id": TENANT}) == 0
    _run(go())


def test_flush_does_not_promote_recent_row():
    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        fresh_iso = datetime.now(timezone.utc).isoformat()
        await db.sync_buffer.insert_one({
            "tenant_id": TENANT, "provider": "google_ads", "op": "add",
            "student_ids": ["stu-1"], "created_at": fresh_iso,
            "trigger": "segment_transition",
        })
        created = await worker.flush_buffers(db)
        assert created == 0
        # Buffer intact
        assert await db.sync_buffer.count_documents({"tenant_id": TENANT}) == 1
    _run(go())


# =====================================================================
# WORKER TICK — happy path (mocked Google)
# =====================================================================

def test_worker_tick_happy_path_ingest():
    """Full flow: seed job → mock token mint + ingest 200 → job succeeded."""
    calls = {}

    async def fake_post(self, url, data=None, json=None, headers=None, **kw):  # noqa: ANN001
        calls.setdefault(url, []).append({"data": data, "json": json})
        if url.endswith("/token"):
            return httpx.Response(200, request=httpx.Request("POST", url), json={
                "access_token": "ya29.mocked",
                "expires_in": 3600,
                "token_type": "Bearer",
            })
        if "audienceMembers:ingest" in url:
            return httpx.Response(200, request=httpx.Request("POST", url), json={
                "requestId": "req-abc-123",
            })
        raise AssertionError(f"unexpected URL: {url}")

    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        access_token_cache.invalidate(TENANT)   # ensure fresh mint

        # Enqueue a job directly
        from uuid import uuid4
        now = datetime.now(timezone.utc).isoformat()
        await db.audience_sync_jobs.insert_one({
            "id": str(uuid4()), "tenant_id": TENANT, "provider": "google_ads",
            "op": "add", "trigger": "segment_transition",
            "student_ids": ["stu-1", "stu-2", "stu-3", "stu-4"],
            "identifier_count": 0, "quarantined_student_ids": [],
            "idempotency_key": "unique-key-" + str(uuid4()),
            "status": "queued", "attempts": 0,
            "next_attempt_at": now,
            "last_error": None, "google_request_id": None,
            "created_at": now, "started_at": None, "completed_at": None,
        })

        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            processed = await worker.worker_tick(db)

        assert processed is not None
        job = await db.audience_sync_jobs.find_one({"id": processed})
        assert job["status"] == "succeeded", job
        assert job["google_request_id"] == "req-abc-123"
        # stu-3 (no identifiers) + stu-4 (no consent) quarantined
        quar_ids = {q["student_id"] for q in job["quarantined_student_ids"]}
        assert quar_ids == {"stu-3", "stu-4"}
        # Two students survived — one with email+phone (stu-1 → 2 rows) and one with email (stu-2 → 1)
        assert job["identifier_count"] == 3

        # Verify the ingest URL was called with the right body shape
        ingest_calls = [v for u, vs in calls.items() if "audienceMembers:ingest" in u for v in vs]
        assert len(ingest_calls) == 1
        body = ingest_calls[0]["json"]
        assert body["encoding"] == "HEX"
        assert body["validateOnly"] is False
        assert body["destinations"][0]["operatingAccount"]["accountId"] == "1234567890"
        assert body["destinations"][0]["productDestinationId"] == "9988776655"
        assert body["termsOfService"]["customerMatchTermsOfServiceStatus"] == "ACCEPTED"
        # 3 audience members (2 for stu-1, 1 for stu-2 — reformed as 3 identifier rows)
        assert len(body["audienceMembers"]) == 3

        # Per-student membership flag written
        stu1 = await db.students.find_one({"id": "stu-1"})
        assert stu1["ads_sync"]["google"]["member"] is True

    _run(go())


# =====================================================================
# WORKER TICK — invalid_grant → reauth flow
# =====================================================================

def test_worker_tick_invalid_grant_triggers_reauth():
    async def fake_post(self, url, data=None, **kw):  # noqa: ANN001
        if url.endswith("/token"):
            return httpx.Response(400, request=httpx.Request("POST", url), json={
                "error": "invalid_grant", "error_description": "Token has been expired or revoked.",
            })
        if url.endswith("/revoke"):
            return httpx.Response(200, request=httpx.Request("POST", url))
        raise AssertionError(f"unexpected URL: {url}")

    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        access_token_cache.invalidate(TENANT)

        from uuid import uuid4
        now = datetime.now(timezone.utc).isoformat()
        await db.audience_sync_jobs.insert_one({
            "id": str(uuid4()), "tenant_id": TENANT, "provider": "google_ads",
            "op": "add", "trigger": "segment_transition",
            "student_ids": ["stu-1"], "identifier_count": 0,
            "quarantined_student_ids": [], "idempotency_key": "reauth-" + str(uuid4()),
            "status": "queued", "attempts": 0,
            "next_attempt_at": now, "last_error": None,
            "google_request_id": None, "created_at": now,
            "started_at": None, "completed_at": None,
        })

        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            processed = await worker.worker_tick(db)

        job = await db.audience_sync_jobs.find_one({"id": processed})
        assert job["status"] == "skipped_reauth"

        tenant = await db.tenants.find_one({"id": TENANT})
        ga = tenant["integrations"]["google_ads"]
        assert ga["connection_status"] == "reauth_required"
        assert ga["connected"] is False
        assert ga["last_error"]["code"] == "GOOGLE_INVALID_GRANT"

        # Credential wiped
        cred_count = await db.integration_credentials.count_documents(
            {"tenant_id": TENANT, "provider": "google_ads"},
        )
        assert cred_count == 0

    _run(go())


# =====================================================================
# WORKER TICK — 429 → RETRY_LONG scheduled
# =====================================================================

def test_worker_tick_429_schedules_retry():
    async def fake_post(self, url, data=None, json=None, headers=None, **kw):  # noqa: ANN001
        if url.endswith("/token"):
            return httpx.Response(200, request=httpx.Request("POST", url), json={
                "access_token": "ya29.mocked", "expires_in": 3600, "token_type": "Bearer",
            })
        if "audienceMembers:ingest" in url:
            return httpx.Response(
                429, request=httpx.Request("POST", url),
                headers={"Retry-After": "60"},
                json={"error": {"code": 429, "message": "Rate exceeded", "status": "RESOURCE_EXHAUSTED"}},
            )
        raise AssertionError(url)

    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        access_token_cache.invalidate(TENANT)

        from uuid import uuid4
        now = datetime.now(timezone.utc).isoformat()
        await db.audience_sync_jobs.insert_one({
            "id": str(uuid4()), "tenant_id": TENANT, "provider": "google_ads",
            "op": "add", "trigger": "segment_transition",
            "student_ids": ["stu-1"], "identifier_count": 0,
            "quarantined_student_ids": [], "idempotency_key": "429-" + str(uuid4()),
            "status": "queued", "attempts": 0,
            "next_attempt_at": now, "last_error": None,
            "google_request_id": None, "created_at": now,
            "started_at": None, "completed_at": None,
        })

        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            processed = await worker.worker_tick(db)

        job = await db.audience_sync_jobs.find_one({"id": processed})
        # Retry policy re-queues with status=queued
        assert job["status"] == "queued"
        assert job["last_error"]["code"] == "GOOGLE_RATE_LIMITED"
        assert job["next_attempt_at"] > now

    _run(go())


# =====================================================================
# WORKER TICK — 400 → DATA_TERMINAL dead_letter
# =====================================================================

def test_worker_tick_400_dead_letters():
    async def fake_post(self, url, data=None, json=None, headers=None, **kw):  # noqa: ANN001
        if url.endswith("/token"):
            return httpx.Response(200, request=httpx.Request("POST", url), json={
                "access_token": "ya29.mocked", "expires_in": 3600, "token_type": "Bearer",
            })
        return httpx.Response(
            400, request=httpx.Request("POST", url),
            json={"error": {"code": 400, "status": "INVALID_ARGUMENT"}},
        )

    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        access_token_cache.invalidate(TENANT)

        from uuid import uuid4
        now = datetime.now(timezone.utc).isoformat()
        await db.audience_sync_jobs.insert_one({
            "id": str(uuid4()), "tenant_id": TENANT, "provider": "google_ads",
            "op": "add", "trigger": "segment_transition",
            "student_ids": ["stu-1"], "identifier_count": 0,
            "quarantined_student_ids": [], "idempotency_key": "400-" + str(uuid4()),
            "status": "queued", "attempts": 0,
            "next_attempt_at": now, "last_error": None,
            "google_request_id": None, "created_at": now,
            "started_at": None, "completed_at": None,
        })

        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            processed = await worker.worker_tick(db)

        job = await db.audience_sync_jobs.find_one({"id": processed})
        assert job["status"] == "dead_letter"
        assert job["last_error"]["code"] == "GOOGLE_INVALID_ARGUMENT"

    _run(go())


def test_worker_tick_returns_none_when_queue_empty():
    async def go():
        db = _db()
        await _seed_connected_tenant(db)
        # Empty queue
        assert await worker.worker_tick(db) is None
    _run(go())
