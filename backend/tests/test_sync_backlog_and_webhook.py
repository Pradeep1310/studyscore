"""Sync-backlog + public webhook + reconciliation E2E tests.

Uses the running FastAPI server via requests, plus direct Mongo access
for state verification. Idempotent — cleans up its own artefacts.
"""
import asyncio
import os
from datetime import datetime, timezone

import pytest
import requests
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")

API_ROOT = os.environ.get("REACT_APP_BACKEND_URL")
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def owner_token():
    resp = requests.post(
        f"{API_ROOT}/api/auth/login",
        json={"email": "owner@globaledu.io", "password": "Owner@123"},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["token"]


@pytest.fixture(scope="module")
def tenant_slug(owner_token):
    resp = requests.get(
        f"{API_ROOT}/api/integrations/webhook-embed",
        headers={"Authorization": f"Bearer {owner_token}"},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["slug"]


@pytest.fixture(scope="module")
def tenant_id():
    async def _get():
        db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
        t = await db.tenants.find_one({"name": "Global Edu Consultants"})
        return t["id"]
    return _run(_get())


# =====================================================================
# PUBLIC WEBHOOK
# =====================================================================

class TestPublicWebhook:
    def test_creates_lead_with_valid_slug(self, tenant_slug, tenant_id):
        payload = {
            "full_name": "Test WebhookUser",
            "email": "webhook_test@example.com",
            "phone": "9876543211",
            "country_interest": "Canada",
        }
        resp = requests.post(f"{API_ROOT}/api/public/leads/{tenant_slug}", json=payload, timeout=10)
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["id"]

        async def check():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            stu = await db.students.find_one({"id": data["id"]})
            assert stu is not None
            assert stu["tenant_id"] == tenant_id
            assert stu["full_name"] == "Test WebhookUser"
            assert stu["source"] == "website"
            assert stu["segment"] == "hot"
            assert stu["stage"] == "inquiry"
            assert stu["marketing_consent"]["granted"] is True
            assert stu["marketing_consent"]["source"] == "public_webhook"
            assert stu["timeline"][0]["by"] == "Public webhook"
            # cleanup
            await db.students.delete_one({"id": data["id"]})
        _run(check())

    def test_rejects_empty_name(self, tenant_slug):
        resp = requests.post(f"{API_ROOT}/api/public/leads/{tenant_slug}", json={"full_name": " "}, timeout=10)
        assert resp.status_code == 400

    def test_returns_404_on_unknown_slug(self):
        resp = requests.post(
            f"{API_ROOT}/api/public/leads/definitely-not-a-real-slug-12345",
            json={"full_name": "Test"}, timeout=10,
        )
        assert resp.status_code == 404

    def test_honeypot_silently_accepts_without_creating(self, tenant_slug, tenant_id):
        resp = requests.post(
            f"{API_ROOT}/api/public/leads/{tenant_slug}",
            json={"full_name": "Bot", "email": "bot@example.com", "website": "http://spammer"},
            timeout=10,
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True
        assert resp.json()["id"] is None

        # And no student was actually persisted with that email
        async def check():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            existing = await db.students.find_one({"email": "bot@example.com"})
            assert existing is None
        _run(check())

    def test_endpoint_is_unauthenticated(self, tenant_slug):
        """Verify the webhook works with NO auth header at all."""
        resp = requests.post(f"{API_ROOT}/api/public/leads/{tenant_slug}",
                             json={"full_name": "NoAuth Test", "email": "noauth@example.com"}, timeout=10)
        assert resp.status_code == 200
        # cleanup
        async def clean():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.students.delete_many({"email": "noauth@example.com"})
        _run(clean())


# =====================================================================
# SYNC-BACKLOG
# =====================================================================

class TestSyncBacklog:
    @pytest.fixture(autouse=True)
    def _cleanup(self, tenant_id):
        yield
        async def clean():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.sync_buffer.delete_many({"tenant_id": tenant_id})
        _run(clean())

    def test_buffers_all_cold_lost_to_both_providers(self, owner_token, tenant_id):
        # Backfill consent on tenant students so they aren't skipped
        async def prep():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            now = datetime.now(timezone.utc).isoformat()
            await db.students.update_many(
                {"tenant_id": tenant_id, "marketing_consent": {"$exists": False}},
                {"$set": {"marketing_consent": {"granted": True, "granted_at": now}}},
            )
            n_dormant = await db.students.count_documents(
                {"tenant_id": tenant_id, "segment": {"$in": ["cold", "lost"]}, "marketing_consent.granted": True},
            )
            return n_dormant
        n_dormant = _run(prep())

        resp = requests.post(
            f"{API_ROOT}/api/recovery/sync-backlog",
            headers={"Authorization": f"Bearer {owner_token}"}, timeout=10,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["buffered"] == n_dormant
        assert set(data["providers"]) == {"google_ads", "meta_ads"}
        assert data["trigger"] == "manual_sync_backlog"

        # Verify sync_buffer contains one row per provider with ALL dormant students
        async def verify():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            for provider in ("google_ads", "meta_ads"):
                buf = await db.sync_buffer.find_one(
                    {"tenant_id": tenant_id, "provider": provider, "op": "add"},
                )
                assert buf is not None
                assert len(buf["student_ids"]) == n_dormant
                assert buf["trigger"] == "manual_sync_backlog"
        _run(verify())

    def test_rbac_counsellor_blocked(self):
        cred = requests.post(
            f"{API_ROOT}/api/auth/login",
            json={"email": "counsellor@globaledu.io", "password": "Counsel@123"}, timeout=10,
        )
        cred.raise_for_status()
        ctok = cred.json()["token"]

        resp = requests.post(
            f"{API_ROOT}/api/recovery/sync-backlog",
            headers={"Authorization": f"Bearer {ctok}"}, timeout=10,
        )
        assert resp.status_code == 403


# =====================================================================
# RECONCILIATION
# =====================================================================

class TestReconciliation:
    def test_reconcile_tenant_buffers_dormant_unmarked(self, tenant_id):
        async def go():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            # Ensure tenant is `connected`
            now = datetime.now(timezone.utc).isoformat()
            await db.tenants.update_one(
                {"id": tenant_id},
                {"$set": {"integrations.google_ads.connection_status": "connected"}},
            )
            # Wipe any pre-existing buffer + last_reconciled marker so this test controls the outcome
            await db.sync_buffer.delete_many({"tenant_id": tenant_id})
            await db.tenants.update_one(
                {"id": tenant_id},
                {"$unset": {"integrations.google_ads.last_reconciled_at": ""}},
            )
            # Ensure consent is present on everyone (so students aren't filtered out)
            await db.students.update_many(
                {"tenant_id": tenant_id, "marketing_consent": {"$exists": False}},
                {"$set": {"marketing_consent": {"granted": True, "granted_at": now}}},
            )
            n_dormant = await db.students.count_documents(
                {"tenant_id": tenant_id, "segment": {"$in": ["cold", "lost"]}, "marketing_consent.granted": True},
            )

            from integrations.google_ads.reconciliation import reconcile_tenant
            result = await reconcile_tenant(db, tenant_id)

            assert result["buffered_add"] == n_dormant
            buf = await db.sync_buffer.find_one(
                {"tenant_id": tenant_id, "provider": "google_ads", "op": "add"},
            )
            assert buf is not None
            assert len(buf["student_ids"]) == n_dormant
            assert buf["trigger"] == "reconciliation"

            # last_reconciled_at now set
            t = await db.tenants.find_one({"id": tenant_id})
            assert t["integrations"]["google_ads"].get("last_reconciled_at")

            # cleanup
            await db.sync_buffer.delete_many({"tenant_id": tenant_id})
            await db.tenants.update_one(
                {"id": tenant_id},
                {"$set": {"integrations.google_ads.connection_status": "disconnected"},
                 "$unset": {"integrations.google_ads.last_reconciled_at": ""}},
            )
        _run(go())

    def test_skips_disconnected_tenant(self, tenant_id):
        async def go():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.tenants.update_one(
                {"id": tenant_id},
                {"$set": {"integrations.google_ads.connection_status": "disconnected"}},
            )
            from integrations.google_ads.reconciliation import reconcile_tenant
            result = await reconcile_tenant(db, tenant_id)
            assert result == {"skipped": "not_connected"}
        _run(go())

    def test_tenants_due_respects_24h_cooldown(self, tenant_id):
        async def go():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            now_iso = datetime.now(timezone.utc).isoformat()
            await db.tenants.update_one(
                {"id": tenant_id},
                {"$set": {
                    "integrations.google_ads.connection_status": "connected",
                    "integrations.google_ads.last_reconciled_at": now_iso,
                }},
            )
            from integrations.google_ads.reconciliation import _tenants_due
            due = await _tenants_due(db)
            assert tenant_id not in due

            # cleanup
            await db.tenants.update_one(
                {"id": tenant_id},
                {"$set": {"integrations.google_ads.connection_status": "disconnected"},
                 "$unset": {"integrations.google_ads.last_reconciled_at": ""}},
            )
        _run(go())
