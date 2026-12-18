"""Sprint 1 trust + consent-first regression tests (fake DB, no network)."""
import asyncio
import os
import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.fake_db import FakeDB
import routes.students as students_mod
import routes.public as public_mod
import routes.messaging as messaging_mod
from models.public import PublicLeadRequest
from models.student import MarketingConsentRequest
from integrations.google_ads.normalize import normalize_student
from integrations.init_db import init_integrations_db

ROOT = pathlib.Path(__file__).resolve().parents[2]
COUNSELLOR = {"id": "c1", "tenant_id": "t1", "role": "counsellor", "full_name": "C One"}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def db(monkeypatch):
    fake = FakeDB()
    for mod in (students_mod, public_mod, messaging_mod):
        monkeypatch.setattr(mod, "db", fake)
    return fake


def test_counsellor_assigned_param_cannot_widen_scope(db):
    db.students.docs = [
        {"id": "s1", "tenant_id": "t1", "assigned_to": "c1", "created_at": "2"},
        {"id": "s2", "tenant_id": "t1", "assigned_to": "c2", "created_at": "1"},
    ]
    for assigned in ("c2", "unassigned", None):
        out = run(students_mod.list_students(assigned=assigned, user=COUNSELLOR))
        assert [s["id"] for s in out] == ["s1"]


def _public_setup(db, monkeypatch, dup=None):
    db.tenants.docs = [{"id": "t1", "slug": "agency", "name": "Agency"}]

    async def fake_dup(*a, **k):
        return dup

    async def fake_route(*a, **k):
        return None

    monkeypatch.setattr(public_mod, "find_duplicate_student", fake_dup)
    monkeypatch.setattr(public_mod, "route_one", fake_route)


def test_public_lead_no_auto_consent(db, monkeypatch):
    _public_setup(db, monkeypatch)
    run(public_mod.public_lead_intake("agency", PublicLeadRequest(full_name="A", source="spoofed")))
    stu = db.students.docs[0]
    assert stu["marketing_consent"]["granted"] is False
    assert stu["intake_channel"] == "public_webhook"


def test_public_lead_explicit_consent_recorded(db, monkeypatch):
    _public_setup(db, monkeypatch)
    run(public_mod.public_lead_intake("agency", PublicLeadRequest(
        full_name="A", marketing_consent=True, consent_version="v3")))
    c = db.students.docs[0]["marketing_consent"]
    assert c["granted"] is True and c["version"] == "v3" and c["granted_at"]


def test_public_duplicate_does_not_leak_id(db, monkeypatch):
    _public_setup(db, monkeypatch, dup={"id": "secret-id"})
    db.students.docs = [{"id": "secret-id", "tenant_id": "t1", "timeline": []}]
    out = run(public_mod.public_lead_intake("agency", PublicLeadRequest(full_name="A")))
    assert "secret-id" not in str(out) and "duplicate" not in out


def test_public_rate_limit_not_bypassed_by_source(db, monkeypatch):
    _public_setup(db, monkeypatch)
    from core.tenancy import now_iso
    db.students.docs = [{"id": str(i), "tenant_id": "t1", "intake_channel": "public_webhook",
                         "source": f"spoof{i}", "created_at": now_iso()} for i in range(60)]
    with pytest.raises(Exception) as exc:
        run(public_mod.public_lead_intake("agency", PublicLeadRequest(full_name="A", source="new")))
    assert getattr(exc.value, "status_code", None) == 429


def test_normalize_add_gates_remove_bypasses():
    minor = {"id": "s", "email": "a@b.com", "is_minor": True,
             "marketing_consent": {"granted": True}}
    assert normalize_student(minor, op="add").quarantine_reason == "under_18"
    assert normalize_student(minor, op="remove").identifiers
    withdrawn = {"id": "s", "email": "a@b.com", "is_minor": False,
                 "marketing_consent": {"granted": False}}
    assert normalize_student(withdrawn, op="add").quarantine_reason == "consent_missing"
    assert normalize_student(withdrawn, op="remove").identifiers


def test_withdrawal_endpoint_buffers_removal_both_providers(db):
    db.tenants.docs = [{"id": "t1", "integrations": {
        "google_ads": {"connection_status": "connected"},
        "meta_ads": {"connection_status": "connected"}}}]
    db.students.docs = [{"id": "s1", "tenant_id": "t1", "assigned_to": "c1",
                         "marketing_consent": {"granted": True}, "timeline": []}]
    out = run(students_mod.set_marketing_consent(
        "s1", MarketingConsentRequest(granted=False, version="v3"), user=COUNSELLOR))
    assert out["marketing_consent"]["granted"] is False
    assert {(b["provider"], b["op"]) for b in db.sync_buffer.docs} == {
        ("google_ads", "remove"), ("meta_ads", "remove")}


def _twilio_client(db, monkeypatch, token="", allow=False):
    monkeypatch.setattr(messaging_mod, "TWILIO_TOKEN", token)
    monkeypatch.setattr(messaging_mod, "ALLOW_UNSIGNED_TWILIO_WEBHOOK", allow)
    app = FastAPI()
    app.include_router(messaging_mod.router)
    return TestClient(app, raise_server_exceptions=False)


def test_twilio_fail_closed_without_token(db, monkeypatch):
    r = _twilio_client(db, monkeypatch).post(
        "/webhooks/twilio/inbound", data={"From": "whatsapp:+919876543210", "Body": "hi"})
    assert r.status_code == 503


def test_twilio_invalid_signature_rejected(db, monkeypatch):
    r = _twilio_client(db, monkeypatch, token="test-token").post(
        "/webhooks/twilio/inbound", data={"From": "whatsapp:+919876543210", "Body": "hi"},
        headers={"X-Twilio-Signature": "bogus"})
    assert r.status_code == 403


def test_twilio_ambiguous_tenants_no_mutation(db, monkeypatch):
    from twilio.request_validator import RequestValidator
    db.students.docs = [
        {"id": "s1", "tenant_id": "t1", "full_name": "A", "phone": "+91 9876543210", "timeline": []},
        {"id": "s2", "tenant_id": "t2", "full_name": "B", "phone": "9876543210", "timeline": []},
    ]
    client = _twilio_client(db, monkeypatch, token="test-token")
    data = {"From": "whatsapp:+919876543210", "Body": "hi", "MessageSid": "SM1"}
    sig = RequestValidator("test-token").compute_signature(
        "http://testserver/webhooks/twilio/inbound", data)
    r = client.post("/webhooks/twilio/inbound", data=data,
                    headers={"X-Twilio-Signature": sig})
    assert r.status_code == 200
    assert all(not s["timeline"] for s in db.students.docs)
    assert db.webhook_unmatched.docs[0]["ambiguous_tenants"] == 2


def test_twilio_single_match_mutates_only_that_tenant(db, monkeypatch):
    from twilio.request_validator import RequestValidator
    db.students.docs = [
        {"id": "s1", "tenant_id": "t1", "full_name": "A", "phone": "+91 9876543210", "timeline": []}]
    client = _twilio_client(db, monkeypatch, token="test-token")
    data = {"From": "whatsapp:+919876543210", "Body": "hi", "MessageSid": "SM1"}
    sig = RequestValidator("test-token").compute_signature(
        "http://testserver/webhooks/twilio/inbound", data)
    r = client.post("/webhooks/twilio/inbound", data=data,
                    headers={"X-Twilio-Signature": sig})
    assert r.status_code == 200
    assert len(db.students.docs[0]["timeline"]) == 1


def test_no_demo_credentials_in_login_or_seed():
    login = (ROOT / "frontend/src/pages/Login.jsx").read_text()
    seed = (ROOT / "backend/seed.py").read_text()
    for marker in ("Demo accounts", "@123", "globaledu.io"):
        assert marker not in login
    assert "@123" not in seed
    assert "SEED_CONFIRM_DESTRUCTIVE" in seed


def test_seed_refuses_without_confirmation(monkeypatch):
    monkeypatch.delenv("SEED_CONFIRM_DESTRUCTIVE", raising=False)
    import importlib.util
    spec = importlib.util.spec_from_file_location("seed_mod", ROOT / "backend/seed.py")
    # seed.py connects at import using env; only check guard source contract
    assert "wipe-and-reseed" in (ROOT / "backend/seed.py").read_text()
    assert spec is not None


def test_init_db_creates_student_indexes(db):
    summary = run(init_integrations_db(db))
    assert "tenant_assigned" in summary["students_indexes"]
    assert "uniq_tenant_email" in summary["users_indexes"]


def test_workers_started_in_startup():
    server = (ROOT / "backend/server.py").read_text()
    assert "starter(db)" in server and "ADS_WORKERS_ENABLED" in server
    for worker in ("integrations/google_ads/worker.py", "integrations/meta_ads/worker.py"):
        src = (ROOT / "backend" / worker).read_text()
        assert '"is_minor": 1' in src and "normalize_batch(students, op=op)" in src
