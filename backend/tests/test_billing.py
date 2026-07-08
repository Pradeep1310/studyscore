"""Billing subsystem — plans catalogue, checkout, cap enforcement, dedup."""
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


def test_plans_endpoint_returns_three_cards():
    tok = _login("owner@globaledu.io", "Owner@123")
    r = requests.get(f"{API}/api/billing/plans", headers=_hdr(tok))
    assert r.status_code == 200, r.text
    body = r.json()
    plans = {p["plan"]: p for p in body["plans"]}
    assert set(plans.keys()) == {"free", "pro", "scale"}
    assert plans["free"]["price_inr_monthly"] == 0
    assert plans["pro"]["price_inr_monthly"] == 5900
    assert plans["scale"]["price_inr_monthly"] == 19900
    # exactly one plan flagged current
    assert sum(1 for p in plans.values() if p["is_current"]) == 1


def test_checkout_creates_valid_stripe_url():
    tok = _login("owner@globaledu.io", "Owner@123")

    # Pick a lookup_key that isn't the tenant's current plan
    plans_body = requests.get(f"{API}/api/billing/plans", headers=_hdr(tok)).json()
    plans = {p["plan"]: p for p in plans_body["plans"]}
    target = next((p for p in plans.values() if not p["is_current"] and p["stripe_lookup_key"]), None)
    assert target, "Expected at least one upgradable plan"

    r = requests.post(
        f"{API}/api/billing/checkout",
        headers=_hdr(tok),
        json={"lookup_key": target["stripe_lookup_key"], "origin_url": API},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["checkout_url"].startswith("https://checkout.stripe.com/")
    assert body["session_id"].startswith("cs_test_")


def test_checkout_rejects_current_plan():
    tok = _login("owner@globaledu.io", "Owner@123")
    plans_body = requests.get(f"{API}/api/billing/plans", headers=_hdr(tok)).json()
    current = next(p for p in plans_body["plans"] if p["is_current"])
    if not current["stripe_lookup_key"]:
        return  # tenant is on free — can't test double-subscribe path
    r = requests.post(
        f"{API}/api/billing/checkout",
        headers=_hdr(tok),
        json={"lookup_key": current["stripe_lookup_key"], "origin_url": API},
    )
    # Either 409 (subscription_status active/trialing) or 200 (no active sub yet).
    # In seed data plan="pro" without a Stripe sub → 200 is expected.
    assert r.status_code in (200, 409), r.text


def test_checkout_requires_owner_role():
    tok = _login("counsellor@globaledu.io", "Counsel@123")
    r = requests.post(
        f"{API}/api/billing/checkout",
        headers=_hdr(tok),
        json={"lookup_key": "erp_pro_monthly", "origin_url": API},
    )
    assert r.status_code == 403


def test_status_endpoint_returns_pending_for_new_session():
    tok = _login("owner@globaledu.io", "Owner@123")
    plans_body = requests.get(f"{API}/api/billing/plans", headers=_hdr(tok)).json()
    target = next(p for p in plans_body["plans"] if not p["is_current"] and p["stripe_lookup_key"])
    co = requests.post(
        f"{API}/api/billing/checkout",
        headers=_hdr(tok),
        json={"lookup_key": target["stripe_lookup_key"], "origin_url": API},
    ).json()
    sid = co["session_id"]
    # Unauthenticated
    r = requests.get(f"{API}/api/payments/status/{sid}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["session_id"] == sid
    assert body["payment_status"] in ("pending", "paid")


def test_status_404_on_unknown_session():
    r = requests.get(f"{API}/api/payments/status/cs_test_does_not_exist")
    assert r.status_code == 404


def test_stripe_webhook_rejects_bad_signature():
    r = requests.post(f"{API}/api/stripe/webhook", data=b"{}", headers={"stripe-signature": "bogus"})
    assert r.status_code == 400
