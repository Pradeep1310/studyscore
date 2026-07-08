"""Deduplication tests for student creation paths.

Covers:
    - POST /api/students returns 409 on duplicate email (case-insensitive)
    - POST /api/students returns 409 on duplicate phone (last-10-digit match)
    - POST /api/students/import counts duplicates in the response instead of
      hard failing
    - POST /api/public/leads/{slug} treats duplicates as ACK 200 with
      duplicate=true and returns the EXISTING student id
"""
import os
import uuid

import requests
import pytest
from dotenv import load_dotenv


load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")

API = os.environ["REACT_APP_BACKEND_URL"]


# --- helpers -------------------------------------------------------

def _owner_token():
    r = requests.post(
        f"{API}/api/auth/login",
        json={"email": "owner@globaledu.io", "password": "Owner@123"},
    )
    r.raise_for_status()
    return r.json()["token"]


def _hdr(tok):
    return {"Authorization": f"Bearer {tok}"}


def _cleanup(tok, student_ids: list):
    for sid in student_ids:
        try:
            requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))
        except Exception:
            pass


# --- authenticated POST /api/students -----------------------------

@pytest.fixture()
def owner_tok():
    return _owner_token()


def test_create_student_duplicate_email_returns_409(owner_tok):
    email = f"dedupe-{uuid.uuid4().hex[:8]}@example.com"
    r1 = requests.post(
        f"{API}/api/students",
        headers=_hdr(owner_tok),
        json={"full_name": "Alice One", "email": email},
    )
    assert r1.status_code == 200, r1.text
    sid = r1.json()["id"]

    try:
        # Same email, mixed case → should collide
        r2 = requests.post(
            f"{API}/api/students",
            headers=_hdr(owner_tok),
            json={"full_name": "Alice Dup", "email": email.upper()},
        )
        assert r2.status_code == 409
        body = r2.json()["detail"]
        assert body["code"] == "duplicate_student"
        assert body["existing"]["id"] == sid
    finally:
        _cleanup(owner_tok, [sid])


def test_create_student_duplicate_phone_tail_returns_409(owner_tok):
    tail = "".join(["9"] + [str((i * 3) % 10) for i in range(9)])  # 10-digit
    r1 = requests.post(
        f"{API}/api/students",
        headers=_hdr(owner_tok),
        json={"full_name": "Bob Phone", "phone": tail,
              "email": f"bobphone-{uuid.uuid4().hex[:8]}@example.com"},
    )
    assert r1.status_code == 200
    sid = r1.json()["id"]

    try:
        # Same tail digits, different formatting → collision
        r2 = requests.post(
            f"{API}/api/students",
            headers=_hdr(owner_tok),
            json={"full_name": "Bob Dup", "phone": f"+91 {tail}",
                  "email": f"otheremail-{uuid.uuid4().hex[:8]}@example.com"},
        )
        assert r2.status_code == 409, r2.text
        assert r2.json()["detail"]["code"] == "duplicate_student"
    finally:
        _cleanup(owner_tok, [sid])


def test_csv_import_counts_duplicates(owner_tok):
    email = f"csvdup-{uuid.uuid4().hex[:8]}@example.com"
    # Seed one
    r1 = requests.post(
        f"{API}/api/students", headers=_hdr(owner_tok),
        json={"full_name": "Original", "email": email},
    )
    sid = r1.json()["id"]

    csv_text = (
        "full_name,email,phone\n"
        f"Fresh Import,fresh-{uuid.uuid4().hex[:8]}@example.com,\n"
        f"Duplicate Import,{email},\n"
    )
    try:
        r = requests.post(
            f"{API}/api/students/import",
            headers=_hdr(owner_tok),
            json={"csv_text": csv_text},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["created"] == 1
        assert body["duplicates"] == 1
        # Cleanup the fresh one too
        created = requests.get(
            f"{API}/api/students?search=Fresh Import", headers=_hdr(owner_tok),
        ).json()
        for s in created:
            if s["full_name"] == "Fresh Import":
                requests.delete(f"{API}/api/students/{s['id']}", headers=_hdr(owner_tok))
    finally:
        _cleanup(owner_tok, [sid])


def test_public_lead_duplicate_returns_existing_id(owner_tok):
    # Fetch slug
    r = requests.get(f"{API}/api/integrations/webhook-embed", headers=_hdr(owner_tok))
    assert r.status_code == 200
    slug = r.json()["slug"]

    # Seed via public webhook
    email = f"publicdup-{uuid.uuid4().hex[:8]}@example.com"
    r1 = requests.post(
        f"{API}/api/public/leads/{slug}",
        json={"full_name": "Webhook Original", "email": email},
    )
    assert r1.status_code == 200, r1.text
    sid = r1.json()["id"]
    assert sid

    try:
        # Second submission with same email → ACK 200 with duplicate=true
        r2 = requests.post(
            f"{API}/api/public/leads/{slug}",
            json={"full_name": "Webhook Dup", "email": email},
        )
        assert r2.status_code == 200
        body = r2.json()
        assert body.get("duplicate") is True
        assert body["id"] == sid
    finally:
        _cleanup(owner_tok, [sid])
