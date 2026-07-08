"""Enterprise features E2E tests: Compliance purge · Counsellor RBAC · Audit trail."""
import asyncio
import os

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
def counsellor_id(counsellor_tok):
    r = requests.get(f"{API}/api/auth/me", headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10)
    return r.json()["user"]["id"]


@pytest.fixture(scope="module")
def manager_tok():
    return _tok("manager@globaledu.io", "Manager@123")


# =====================================================================
# COUNSELLOR RBAC
# =====================================================================

class TestCounsellorRBAC:
    def test_list_scoped_to_assigned(self, owner_tok, counsellor_tok, counsellor_id):
        oall = requests.get(f"{API}/api/students", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10).json()
        cown = requests.get(f"{API}/api/students", headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10).json()
        assert len(cown) <= len(oall)
        # Every student the counsellor sees must be assigned to them.
        for s in cown:
            assert s.get("assigned_to") == counsellor_id, s

    def test_get_non_owned_returns_404(self, owner_tok, counsellor_tok, counsellor_id):
        oall = requests.get(f"{API}/api/students", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10).json()
        other = next((s for s in oall if s.get("assigned_to") != counsellor_id), None)
        assert other is not None, "test needs a non-counsellor-owned student"
        r = requests.get(
            f"{API}/api/students/{other['id']}",
            headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10,
        )
        assert r.status_code == 404

    def test_put_non_owned_returns_404(self, owner_tok, counsellor_tok, counsellor_id):
        oall = requests.get(f"{API}/api/students", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10).json()
        other = next((s for s in oall if s.get("assigned_to") != counsellor_id), None)
        r = requests.put(
            f"{API}/api/students/{other['id']}",
            json={"segment": "cold"},
            headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10,
        )
        assert r.status_code == 404

    def test_kanban_non_owned_returns_404(self, owner_tok, counsellor_tok, counsellor_id):
        oall = requests.get(f"{API}/api/students", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10).json()
        other = next((s for s in oall if s.get("assigned_to") != counsellor_id), None)
        r = requests.post(
            f"{API}/api/kanban/move",
            json={"student_id": other["id"], "dimension": "segment", "value": "cold"},
            headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10,
        )
        assert r.status_code == 404

    def test_delete_non_owned_returns_404(self, owner_tok, counsellor_tok, counsellor_id):
        oall = requests.get(f"{API}/api/students", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10).json()
        other = next((s for s in oall if s.get("assigned_to") != counsellor_id), None)
        r = requests.delete(
            f"{API}/api/students/{other['id']}",
            headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10,
        )
        assert r.status_code == 404

    def test_recovery_queue_scoped(self, owner_tok, counsellor_tok, counsellor_id):
        owner_q = requests.get(f"{API}/api/recovery/queue", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10).json()
        c_q = requests.get(f"{API}/api/recovery/queue", headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10).json()
        # Total dormant students visible to the counsellor MUST NOT exceed the owner's view
        assert c_q["total"] <= owner_q["total"]
        # Every student in every bucket must be assigned to this counsellor
        for bucket in ("30d", "60d", "90d_plus"):
            for s in c_q.get(bucket, []):
                assert s["assigned_to"] == counsellor_id


# =====================================================================
# COMPLIANCE PURGE
# =====================================================================

class TestCompliancePurge:
    def _create_test_student(self, owner_tok):
        r = requests.post(
            f"{API}/api/students",
            json={
                "full_name": "Purge Test Student",
                "email": "purge_test@gmail.com",
                "phone": "9876543210",
                "country_interest": "Canada",
                "segment": "cold",
            },
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        r.raise_for_status()
        return r.json()["id"]

    def test_owner_can_purge(self, owner_tok):
        sid = self._create_test_student(owner_tok)
        r = requests.delete(
            f"{API}/api/students/{sid}/purge",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is True
        assert data["purged"] is True
        assert set(data["providers_notified"]) == {"google_ads", "meta_ads"}
        assert data["hashed_identifiers_queued_for_removal"] == 1

        # Student is gone
        get = requests.get(f"{API}/api/students/{sid}", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10)
        assert get.status_code == 404

    def test_purge_buffers_remove_with_pre_hashed(self, owner_tok):
        sid = self._create_test_student(owner_tok)
        requests.delete(f"{API}/api/students/{sid}/purge", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10)

        async def check():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            for provider in ("google_ads", "meta_ads"):
                buf = await db.sync_buffer.find_one({"provider": provider, "op": "remove", "trigger": "compliance_purge"})
                assert buf is not None
                assert sid in buf["student_ids"]
                ph = [h for h in buf.get("pre_hashed_identifiers", []) if h["student_id"] == sid]
                assert len(ph) == 1
                assert ph[0].get("email_sha256") and ph[0].get("phone_sha256")
            # Cleanup buffer + audit rows for this test
            await db.sync_buffer.delete_many({"student_ids": sid})
            await db.activity_logs.delete_many({"target_id": sid})
        _run(check())

    def test_purge_writes_audit_log(self, owner_tok):
        sid = self._create_test_student(owner_tok)
        requests.delete(f"{API}/api/students/{sid}/purge", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10)

        # Fetch audit log
        r = requests.get(
            f"{API}/api/audit-logs?action=student.purged",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        assert r.status_code == 200
        matching = [i for i in r.json()["items"] if i["target_id"] == sid]
        assert len(matching) == 1
        entry = matching[0]
        assert entry["actor_name"] == "Anita Desai"    # owner name from seed
        assert entry["actor_role"] == "agency_owner"
        assert entry["target_name"] == "Purge Test Student"
        assert entry["meta"]["email_present"] is True
        assert entry["meta"]["phone_present"] is True
        assert set(entry["meta"]["providers_notified"]) == {"google_ads", "meta_ads"}
        # No raw email or hash in the meta
        assert "purge_test@gmail.com" not in str(entry["meta"])

        # Cleanup
        async def clean():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.sync_buffer.delete_many({"student_ids": sid})
            await db.activity_logs.delete_many({"target_id": sid})
        _run(clean())

    def test_counsellor_cannot_purge(self, owner_tok, counsellor_tok):
        sid = self._create_test_student(owner_tok)
        r = requests.delete(
            f"{API}/api/students/{sid}/purge",
            headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10,
        )
        assert r.status_code == 403
        # Cleanup — owner deletes
        requests.delete(f"{API}/api/students/{sid}/purge", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10)

        async def clean():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.sync_buffer.delete_many({"student_ids": sid})
            await db.activity_logs.delete_many({"target_id": sid})
        _run(clean())

    def test_manager_cannot_purge(self, owner_tok, manager_tok):
        sid = self._create_test_student(owner_tok)
        r = requests.delete(
            f"{API}/api/students/{sid}/purge",
            headers={"Authorization": f"Bearer {manager_tok}"}, timeout=10,
        )
        assert r.status_code == 403
        requests.delete(f"{API}/api/students/{sid}/purge", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10)

        async def clean():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.sync_buffer.delete_many({"student_ids": sid})
            await db.activity_logs.delete_many({"target_id": sid})
        _run(clean())


# =====================================================================
# AUDIT LOG ENDPOINT
# =====================================================================

class TestAuditLogEndpoint:
    def test_owner_can_read(self, owner_tok):
        r = requests.get(f"{API}/api/audit-logs?per_page=10", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10)
        assert r.status_code == 200
        data = r.json()
        assert "items" in data
        assert "total" in data
        assert "page" in data
        assert data["page"] == 1

    def test_manager_forbidden(self, manager_tok):
        r = requests.get(f"{API}/api/audit-logs", headers={"Authorization": f"Bearer {manager_tok}"}, timeout=10)
        assert r.status_code == 403

    def test_counsellor_forbidden(self, counsellor_tok):
        r = requests.get(f"{API}/api/audit-logs", headers={"Authorization": f"Bearer {counsellor_tok}"}, timeout=10)
        assert r.status_code == 403

    def test_pagination_bounds_clamped(self, owner_tok):
        # Per_page over 100 must clamp to 100
        r = requests.get(
            f"{API}/api/audit-logs?per_page=5000",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        assert r.status_code == 200
        assert r.json()["per_page"] == 100

    def test_filter_by_action(self, owner_tok):
        r = requests.get(
            f"{API}/api/audit-logs?action=student.purged",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        assert r.status_code == 200
        # Every returned item matches the filter
        for i in r.json()["items"]:
            assert i["action"] == "student.purged"

    def test_stage_change_is_logged(self, owner_tok):
        """Verify PUT /students updates → audit log entries for stage_changed."""
        # Grab a warm student we can safely mutate
        oall = requests.get(f"{API}/api/students", headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10).json()
        target = next((s for s in oall if s.get("stage") == "inquiry"), None)
        if target is None:
            pytest.skip("no student in stage=inquiry for this test")

        # Move stage
        requests.put(
            f"{API}/api/students/{target['id']}",
            json={"stage": "shortlisting"},
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        r = requests.get(
            f"{API}/api/audit-logs?action=student.stage_changed",
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        matching = [i for i in r.json()["items"] if i["target_id"] == target["id"] and i["meta"].get("to") == "shortlisting"]
        assert len(matching) >= 1

        # Restore
        requests.put(
            f"{API}/api/students/{target['id']}",
            json={"stage": "inquiry"},
            headers={"Authorization": f"Bearer {owner_tok}"}, timeout=10,
        )
        async def clean():
            db = AsyncIOMotorClient(MONGO_URL)[DB_NAME]
            await db.activity_logs.delete_many({"target_id": target["id"]})
        _run(clean())
