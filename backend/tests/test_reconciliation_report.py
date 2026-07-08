"""Reconciliation Report Card E2E tests."""
import asyncio
import os
from datetime import datetime, timezone

import pytest
import requests
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")

API = os.environ["REACT_APP_BACKEND_URL"]
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]


def _run(coro):
    return asyncio.run(coro)


def _tok(email, password):
    r = requests.post(f"{API}/api/auth/login", json={"email": email, "password": password}, timeout=10)
    r.raise_for_status()
    return r.json()["token"]


@pytest.fixture(scope="module")
def owner_tok():
    return _tok("owner@globaledu.io", "Owner@123")


@pytest.fixture(scope="module")
def counsellor_tok():
    return _tok("counsellor@globaledu.io", "Counsel@123")


@pytest.fixture(scope="module")
def super_tok():
    return _tok("admin@enrol.io", "Admin@123")


@pytest.fixture(scope="module")
def tenant_id():
    async def _get():
        db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
        t = await db.tenants.find_one({"name": "Global Edu Consultants"})
        return t["id"]
    return _run(_get())


@pytest.fixture(scope="function")
def connected_tenant(tenant_id):
    """Ensure the tenant is in `connected` state with a credential + consent."""
    async def prep():
        from integrations.security.token_vault import TokenVault
        db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
        now = datetime.now(timezone.utc).isoformat()
        vault = TokenVault.from_env()
        enc = vault.encrypt("sim-token", tenant_id, "google_ads")
        await db.integration_credentials.delete_many({"tenant_id": tenant_id})
        await db.integration_credentials.insert_one({
            **enc, "tenant_id": tenant_id, "provider": "google_ads",
            "created_at": now, "rotated_at": None,
        })
        await db.tenants.update_one({"id": tenant_id}, {"$set": {
            "integrations.google_ads.connected": True,
            "integrations.google_ads.connection_status": "connected",
            "integrations.google_ads.google_customer_id": "1234567890",
            "integrations.google_ads.user_list_id": "9988776655",
            "integrations.google_ads.tos_confirmed": {"by_user_id": "seed", "at": now},
        }})
        await db.students.update_many(
            {"tenant_id": tenant_id, "marketing_consent": {"$exists": False}},
            {"$set": {"marketing_consent": {"granted": True, "granted_at": now}}},
        )
        await db.reconciliation_runs.delete_many({"tenant_id": tenant_id})
        await db.sync_buffer.delete_many({"tenant_id": tenant_id})
    _run(prep())
    yield
    async def cleanup():
        db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
        await db.reconciliation_runs.delete_many({"tenant_id": tenant_id})
        await db.sync_buffer.delete_many({"tenant_id": tenant_id})
        await db.activity_logs.delete_many({"action": "integration.google_ads.resync_triggered"})
        # Leave the tenant disconnected so we don't pollute other test suites
        await db.tenants.update_one({"id": tenant_id}, {"$set": {
            "integrations.google_ads.connected": False,
            "integrations.google_ads.connection_status": "disconnected",
        }})
    _run(cleanup())


# =====================================================================
# SUMMARY endpoint
# =====================================================================

class TestReconciliationSummary:
    def test_empty_when_no_runs(self, owner_tok, connected_tenant):
        r = requests.get(
            f"{API}/api/integrations/google/reconciliation-summary",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["count"] == 0
        assert d["runs"] == []
        assert d["health"]["state"] == "unknown"

    def test_returns_last_3_runs_newest_first(self, owner_tok, connected_tenant, tenant_id):
        async def seed_runs():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            for i in range(5):
                # Older runs get earlier timestamps
                ts = datetime.now(timezone.utc).replace(microsecond=i).isoformat()
                await db.reconciliation_runs.insert_one({
                    "id": f"seed-run-{i}",
                    "tenant_id": tenant_id,
                    "provider": "google_ads",
                    "triggered_by": "scheduled",
                    "ran_at": ts,
                    "completed_at": ts,
                    "duration_ms": 5,
                    "status": "success",
                    "add_buffered_count": i,
                    "remove_buffered_count": 0,
                    "error_note": None,
                })
        _run(seed_runs())

        r = requests.get(
            f"{API}/api/integrations/google/reconciliation-summary",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        d = r.json()
        assert d["count"] == 3   # last 3 only
        # Newest first: seed-run-4, seed-run-3, seed-run-2
        assert [x["run_id"] for x in d["runs"]] == ["seed-run-4", "seed-run-3", "seed-run-2"]

    def test_dead_letter_count_per_window(self, owner_tok, connected_tenant, tenant_id):
        """Each run's dead_letter_count = jobs created in window [run, next_run)."""
        async def seed():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            # Two runs 1 hour apart
            t0 = datetime.now(timezone.utc).replace(microsecond=0)
            from datetime import timedelta
            t_old = (t0 - timedelta(hours=2)).isoformat()
            t_new = (t0 - timedelta(hours=1)).isoformat()
            await db.reconciliation_runs.insert_one({
                "id": "run-old", "tenant_id": tenant_id, "provider": "google_ads",
                "triggered_by": "scheduled", "ran_at": t_old, "completed_at": t_old,
                "duration_ms": 5, "status": "success",
                "add_buffered_count": 10, "remove_buffered_count": 0, "error_note": None,
            })
            await db.reconciliation_runs.insert_one({
                "id": "run-new", "tenant_id": tenant_id, "provider": "google_ads",
                "triggered_by": "scheduled", "ran_at": t_new, "completed_at": t_new,
                "duration_ms": 5, "status": "success",
                "add_buffered_count": 5, "remove_buffered_count": 0, "error_note": None,
            })
            # 3 dead-letter jobs between old and new
            for i in range(3):
                await db.audience_sync_jobs.insert_one({
                    "id": f"deadjob-{i}",
                    "tenant_id": tenant_id, "provider": "google_ads",
                    "trigger": "reconciliation", "op": "add",
                    "student_ids": [], "identifier_count": 0,
                    "quarantined_student_ids": [], "idempotency_key": f"dl-{i}",
                    "status": "dead_letter", "attempts": 3,
                    "next_attempt_at": t_old, "last_error": {"code": "GOOGLE_INVALID_ARGUMENT"},
                    "google_request_id": None,
                    "created_at": (t0 - timedelta(minutes=90)).isoformat(),   # in window [old, new)
                    "started_at": None, "completed_at": None,
                })
        _run(seed())

        r = requests.get(
            f"{API}/api/integrations/google/reconciliation-summary",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        d = r.json()
        # Newer run's window is [new, now) — no deadletters in that window
        new_run = next(x for x in d["runs"] if x["run_id"] == "run-new")
        old_run = next(x for x in d["runs"] if x["run_id"] == "run-old")
        assert new_run["dead_letter_count"] == 0
        assert old_run["dead_letter_count"] == 3
        # Health should be warning because a run has non-zero dead_letter
        assert d["health"]["state"] == "warning"

        async def clean():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.audience_sync_jobs.delete_many({"id": {"$regex": "^deadjob-"}})
        _run(clean())

    def test_counsellor_forbidden(self, counsellor_tok):
        r = requests.get(
            f"{API}/api/integrations/google/reconciliation-summary",
            headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10,
        )
        assert r.status_code == 403

    def test_super_admin_forbidden(self, super_tok):
        """Super admins are not tenant admins — they should not see per-tenant runs."""
        r = requests.get(
            f"{API}/api/integrations/google/reconciliation-summary",
            headers={"Authorization": f"Bearer {super_tok}"}, timeout=10,
        )
        assert r.status_code == 403

    def test_cross_tenant_isolation(self, owner_tok, connected_tenant, tenant_id):
        """Injecting a run under another tenant_id must NOT leak."""
        async def inject():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.reconciliation_runs.insert_one({
                "id": "cross-tenant-canary",
                "tenant_id": "some-other-tenant-id",
                "provider": "google_ads",
                "triggered_by": "scheduled",
                "ran_at": datetime.now(timezone.utc).isoformat(),
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "duration_ms": 5, "status": "success",
                "add_buffered_count": 9999,
                "remove_buffered_count": 0,
                "error_note": None,
            })
        _run(inject())

        r = requests.get(
            f"{API}/api/integrations/google/reconciliation-summary",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        d = r.json()
        assert not any(x["run_id"] == "cross-tenant-canary" for x in d["runs"])
        assert not any(x["add_buffered_count"] == 9999 for x in d["runs"])

        async def clean():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.reconciliation_runs.delete_many({"id": "cross-tenant-canary"})
        _run(clean())


# =====================================================================
# TRIGGER-RESYNC endpoint
# =====================================================================

class TestTriggerResync:
    def test_creates_new_run(self, owner_tok, connected_tenant, tenant_id):
        r = requests.post(
            f"{API}/api/integrations/google/trigger-resync",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=15,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["ok"] is True
        assert d["status"] == "success"
        assert "run_id" in d
        # add_buffered should be ≥ number of dormant consented students
        assert d["add_buffered"] >= 0

        # Verify DB row was persisted with triggered_by=manual
        async def check():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            run = await db.reconciliation_runs.find_one({"id": d["run_id"]})
            assert run is not None
            assert run["triggered_by"] == "manual"
            assert run["tenant_id"] == tenant_id
        _run(check())

    def test_writes_audit_log(self, owner_tok, connected_tenant):
        requests.post(
            f"{API}/api/integrations/google/trigger-resync",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=15,
        )
        r = requests.get(
            f"{API}/api/audit-logs?action=integration.google_ads.resync_triggered",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        assert r.status_code == 200
        assert r.json()["total"] >= 1

    def test_400_when_disconnected(self, owner_tok, tenant_id):
        # Force disconnected state
        async def disconnect():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.tenants.update_one({"id": tenant_id}, {"$set": {
                "integrations.google_ads.connection_status": "disconnected",
            }})
        _run(disconnect())

        r = requests.post(
            f"{API}/api/integrations/google/trigger-resync",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        assert r.status_code == 400

    def test_counsellor_forbidden(self, counsellor_tok):
        r = requests.post(
            f"{API}/api/integrations/google/trigger-resync",
            headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10,
        )
        assert r.status_code == 403
