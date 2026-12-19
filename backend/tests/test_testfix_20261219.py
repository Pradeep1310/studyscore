"""Regressions from Pradeep's 2026-12-19 live mobile testing."""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tests.fake_db import FakeDB  # noqa: E402
from core.security import get_current_user  # noqa: E402
from services import smart_import  # noqa: E402
import routes.analytics as analytics_module  # noqa: E402
import routes.recovery as recovery_module  # noqa: E402

USER = {"id": "u1", "tenant_id": "t1", "full_name": "Test", "role": "agency_owner"}


def _client(monkeypatch, module, docs):
    db = FakeDB()
    db.students.docs.extend(docs)
    monkeypatch.setattr(module, "db", db)
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_current_user] = lambda: USER
    return TestClient(app, raise_server_exceptions=False)


def _student(**kw):
    base = {"id": kw.pop("id"), "tenant_id": "t1", "full_name": "S",
            "segment": "warm", "stage": "inquiry", "timeline": []}
    base.update(kw)
    return base


def test_funnel_counts_legacy_application_stage(monkeypatch):
    docs = [_student(id="1", stage="application"),
            _student(id="2", stage="applying"),
            _student(id="3", stage="enrolled")]
    client = _client(monkeypatch, analytics_module, docs)
    data = client.get("/analytics/dashboard").json()
    funnel = {f["stage"]: f["count"] for f in data["funnel"]}
    assert funnel["applying"] == 2
    assert data["revenue_recovered"] == 90000
    assert data["currency"] == "INR"  # default for existing tenants


def test_recovery_buckets_use_real_dates(monkeypatch):
    now = datetime.now(timezone.utc)
    docs = [
        _student(id="fresh", segment="cold",
                 created_at=now.isoformat()),  # imported today, no contact date
        _student(id="old", segment="lost",
                 last_contact_at=(now - timedelta(days=120)).isoformat()),
        _student(id="mid", segment="cold",
                 last_contact_at=(now - timedelta(days=45)).isoformat()),
        _student(id="nodate", segment="cold"),
    ]
    client = _client(monkeypatch, recovery_module, docs)
    data = client.get("/recovery/queue").json()
    ids = {k: [s["id"] for s in v] for k, v in data["buckets"].items()}
    assert ids["recent"] == ["fresh"]
    assert ids["90d_plus"] == ["old"]
    assert ids["30d"] == ["mid"]
    assert ids["unknown"] == ["nodate"]
    assert data["total"] == 4
    fresh = data["buckets"]["recent"][0]
    assert fresh["stale_days"] == 0


def test_smart_import_last_contacted_column():
    headers = ["Student Name", "Mobile No.", "Last Contacted"]
    mapping = smart_import.detect_mapping(headers)
    assert mapping[2] == "last_contact_at"
    student = smart_import.row_to_student(
        ["Asha", "9999999999", "02/11/2026"], mapping)
    assert student["last_contact_at"] == "2026-11-02"


def test_currency_settings_global(monkeypatch):
    import routes.settings as settings_module
    db = FakeDB()
    db.tenants.docs.append({"id": "t1", "name": "Kathmandu Agency"})
    monkeypatch.setattr(settings_module, "db", db)
    app = FastAPI(); app.include_router(settings_module.router)
    app.dependency_overrides[get_current_user] = lambda: USER
    from core.security import require_roles
    client = TestClient(app, raise_server_exceptions=False)
    got = client.get("/settings/currency").json()
    assert got["currency"] == "INR"
    codes = [c["code"] for c in got["supported"]]
    for code in ("NPR", "BDT", "LKR", "USD", "GBP", "AED"):
        assert code in codes
    # owner/manager role dependency is enforced by require_roles in prod;
    # here override it to exercise the handler logic
    app.dependency_overrides[require_roles("agency_owner", "manager")] = lambda: USER
    # require_roles returns a fresh dependency each call, so instead call
    # the handler directly for the update path
    import asyncio
    req = settings_module.CurrencySettingsRequest(
        currency="NPR", avg_commission_estimate=200000)
    out = asyncio.run(settings_module.update_currency_settings(req, USER))
    assert out["currency"] == "NPR"
    assert out["locale"] == "ne-NP"
    assert out["avg_commission_estimate"] == 200000
    assert db.tenants.docs[0]["currency"] == "NPR"
