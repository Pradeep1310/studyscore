"""Super-Admin MRR dashboard — endpoint tests."""
import os

import requests
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")

API = os.environ["REACT_APP_BACKEND_URL"]


def _login(email, pw):
    r = requests.post(f"{API}/api/auth/login", json={"email": email, "password": pw})
    r.raise_for_status()
    return r.json()["token"]


def _hdr(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_mrr_kpis_super_admin_only():
    # Owner may not see platform MRR
    r = requests.get(
        f"{API}/api/admin/billing/mrr",
        headers=_hdr(_login("owner@globaledu.io", "Owner@123")),
    )
    assert r.status_code == 403

    # Counsellor may not either
    r = requests.get(
        f"{API}/api/admin/billing/mrr",
        headers=_hdr(_login("counsellor@globaledu.io", "Counsel@123")),
    )
    assert r.status_code == 403


def test_mrr_kpis_shape():
    r = requests.get(
        f"{API}/api/admin/billing/mrr",
        headers=_hdr(_login("admin@enrol.io", "Admin@123")),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    for key in ("mrr_inr", "arr_inr", "mrr_by_plan", "subscribers", "movement_30d"):
        assert key in body

    subs = body["subscribers"]
    for key in ("active_total", "by_plan", "trialing", "past_due", "free"):
        assert key in subs

    mv = body["movement_30d"]
    for key in ("new_mrr_inr", "churned_mrr_inr", "net_mrr_inr", "canceled_count", "new_subscriber_count", "churn_rate_pct"):
        assert key in mv

    # ARR = MRR * 12 invariant
    assert body["arr_inr"] == body["mrr_inr"] * 12
    # Non-negative counts
    assert body["mrr_inr"] >= 0
    assert subs["active_total"] >= 0


def test_tenants_billing_table_shape():
    r = requests.get(
        f"{API}/api/admin/billing/tenants",
        headers=_hdr(_login("admin@enrol.io", "Admin@123")),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    for key in ("total", "page", "per_page", "pages", "items"):
        assert key in body
    for row in body["items"]:
        for key in ("tenant_id", "name", "slug", "plan", "mrr_inr", "student_count", "counsellor_count", "limits"):
            assert key in row


def test_tenants_billing_table_filters():
    tok = _hdr(_login("admin@enrol.io", "Admin@123"))
    r = requests.get(f"{API}/api/admin/billing/tenants?plan=pro", headers=tok)
    assert r.status_code == 200
    for row in r.json()["items"]:
        assert row["plan"] == "pro"

    r = requests.get(f"{API}/api/admin/billing/tenants?status=active", headers=tok)
    assert r.status_code == 200
    for row in r.json()["items"]:
        assert row["subscription_status"] == "active"


def test_recent_transactions_shape():
    r = requests.get(
        f"{API}/api/admin/billing/recent-transactions?limit=5",
        headers=_hdr(_login("admin@enrol.io", "Admin@123")),
    )
    assert r.status_code == 200
    assert "items" in r.json()


def test_sync_from_stripe_super_admin_only():
    r = requests.post(
        f"{API}/api/admin/billing/sync-from-stripe",
        headers=_hdr(_login("owner@globaledu.io", "Owner@123")),
    )
    assert r.status_code == 403


def test_sync_from_stripe_happy_path():
    r = requests.post(
        f"{API}/api/admin/billing/sync-from-stripe",
        headers=_hdr(_login("admin@enrol.io", "Admin@123")),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert "updated" in body
    assert "errors" in body
    assert isinstance(body["errors"], list)
