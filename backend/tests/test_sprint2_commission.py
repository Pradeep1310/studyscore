"""Sprint 2: commission money hardening — roles, Decimal, cumulative
partial payments, duplicate batch, validation, pagination, overview."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.fake_db import FakeDB, DeterministicClock
from core.security import get_current_user
import routes.commission as comm
import routes.commission_claims as claims_mod

USER = {"id": "u1", "tenant_id": "t1", "full_name": "Owner", "role": "agency_owner"}

@pytest.fixture()
def env(monkeypatch):
    db = FakeDB(); clock = DeterministicClock()
    for m in (comm, claims_mod):
        monkeypatch.setattr(m, "db", db); monkeypatch.setattr(m, "now_iso", clock.now_iso)
    app = FastAPI(); app.include_router(comm.router); app.include_router(claims_mod.router)
    app.dependency_overrides[get_current_user] = lambda: USER
    return TestClient(app), db

def setup_case(client, rate=10, fee=100000):
    p = client.post("/commission/partners", json={"name": "Agg", "type": "aggregator"}).json()
    client.post("/commission/rate-cards", json={
        "partner_id": p["id"], "university_id": "uni1", "university_name": "Deakin",
        "program_level": "masters", "rate_type": "percentage", "rate_value": rate,
        "currency": "AUD", "commission_base": "first_year_tuition", "tax_treatment": "none"})
    case = client.post("/commission/cases", json={
        "student_id": "s1", "university_id": "uni1", "university_name": "Deakin",
        "program_type": "MBA", "program_level": "masters", "intake": "2027-02",
        "payer_partner_id": p["id"], "claim_chain": "aggregator",
        "fee_base": {"amount": fee, "currency": "AUD"}}).json()
    return p, case

def test_decimal_expected_no_float_drift(env):
    client, _ = env
    _, case = setup_case(client, rate=33.333, fee=99999.99)
    # 99999.99 * 33.333% = 33332.9966... -> 33333.0 exactly at 2dp
    assert case["expected_commission"]["amount"] == 33333.0

def test_counsellor_blocked_from_commercial_endpoints(env, monkeypatch):
    client, _ = env
    setup_case(client)
    USER2 = dict(USER, role="counsellor")
    client.app.dependency_overrides[get_current_user] = lambda: USER2
    for url in ["/commission/partners", "/commission/rate-cards", "/commission/cases",
                "/commission/claims", "/commission/remittances", "/commission/overview"]:
        assert client.get(url).status_code == 403, url
    client.app.dependency_overrides[get_current_user] = lambda: dict(USER, role="staff")
    assert client.get("/commission/claims").status_code == 403

def test_positive_amount_validation(env):
    client, _ = env
    p, case = setup_case(client)
    assert client.post("/commission/remittances", json={
        "partner_id": p["id"], "received_amount": -5, "received_currency": "AUD"}).status_code == 422
    assert client.post(f"/commission/cases/{case['id']}/installment-claims", json={
        "claimed_amount": 0, "trigger_condition": "census_p1", "installment_total": 2,
        "subsequent_trigger_conditions": ["census_p2"]}).status_code == 422

def test_partial_payments_cumulative_then_reconcile(env):
    client, _ = env
    p, case = setup_case(client)  # expected 10000
    claim = client.post(f"/commission/cases/{case['id']}/claims", json={}).json()
    assert claim["claimed_amount"]["amount"] == 10000.0
    r1 = client.post(f"/commission/claims/{claim['id']}/payment", json={
        "gross_amount": 4000, "received_currency": "AUD"}).json()
    c = client.get(f"/commission/claims/{claim['id']}").json()
    assert c["status"] in ("raised", "overdue") and c["payment_state"] == "partial"
    assert c["outstanding_amount"] == 6000.0 and c["amount_received_net"] == 4000.0
    client.post(f"/commission/claims/{claim['id']}/payment", json={
        "gross_amount": 6000, "received_currency": "AUD",
        "deductions": [{"category": "bank_charges", "amount": 25}]})
    c = client.get(f"/commission/claims/{claim['id']}").json()
    assert c["status"] == "reconciled_with_deductions" and c["outstanding_amount"] == 0.0
    assert c["amount_received_gross"] == 10000.0 and c["amount_received_net"] == 9975.0

def test_duplicate_batch_lines_rejected(env):
    client, _ = env
    p, case = setup_case(client)
    claim = client.post(f"/commission/cases/{case['id']}/claims", json={}).json()
    rem = client.post("/commission/remittances", json={
        "partner_id": p["id"], "received_amount": 10000, "received_currency": "AUD"}).json()
    line = {"claim_id": claim["id"], "line_type": "commission", "gross_amount": 5000}
    r = client.post(f"/commission/remittances/{rem['id']}/lines", json={"lines": [line, line]})
    assert r.status_code == 400 and "Duplicate" in r.text

def test_installment_headroom_and_aging_and_clawback(env):
    client, db = env
    p, case = setup_case(client)
    client.post(f"/commission/cases/{case['id']}/progress", json={"stage": "enrolled", "date": "2027-01-10T00:00:00+00:00"})
    plan = client.post(f"/commission/cases/{case['id']}/installment-claims", json={
        "claimed_amount": 6000, "trigger_condition": "on_enrolment", "installment_total": 2,
        "subsequent_trigger_conditions": ["census_p1"]}).json()["plan"]
    assert plan[1]["status"] == "pending_trigger"
    # headroom breach: 6000 claimed, ceiling 10000, asking 5000 after trigger
    client.post(f"/commission/cases/{case['id']}/progress", json={"stage": "census_passed", "date": "2027-03-01T00:00:00+00:00"})
    r = client.post(f"/commission/claims/{plan[1]['id']}/raise-installment",
                    json={"claimed_amount": 5000})
    assert r.status_code == 400
    r = client.post(f"/commission/claims/{plan[1]['id']}/raise-installment",
                    json={"claimed_amount": 4000})
    assert r.status_code == 200
    claw = client.post(f"/commission/cases/{case['id']}/clawback-claims",
                       json={"claimed_amount": 1500, "note": "withdrew"})
    assert claw.status_code == 200 and claw.json()["claimed_amount"]["amount"] == -1500.0

def test_pagination_and_overview(env):
    client, _ = env
    for i in range(3):
        client.post("/commission/partners", json={"name": f"P{i}", "type": "pathway"})
    legacy = client.get("/commission/partners").json()
    assert isinstance(legacy, list) and len(legacy) == 3
    page = client.get("/commission/partners?limit=2&offset=0").json()
    assert page["total"] == 3 and page["has_more"] is True and len(page["items"]) == 2
    page2 = client.get("/commission/partners?limit=2&offset=2").json()
    assert len(page2["items"]) == 1 and page2["has_more"] is False
    p, case = setup_case(client)
    client.post(f"/commission/cases/{case['id']}/claims", json={})
    ov = client.get("/commission/overview").json()
    aud = [b for b in ov["by_currency"] if b["currency"] == "AUD"][0]
    assert aud["expected"] == 10000.0 and aud["claimed"] == 10000.0 and aud["outstanding"] == 10000.0
    assert ov["counts"]["cases"] == 1
