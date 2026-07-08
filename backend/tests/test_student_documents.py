"""Student documents subsystem — E2E tests."""
import os
import uuid

import requests
import pytest
from dotenv import load_dotenv


load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")

API = os.environ["REACT_APP_BACKEND_URL"]


def _owner_token():
    r = requests.post(
        f"{API}/api/auth/login",
        json={"email": "owner@globaledu.io", "password": "Owner@123"},
    )
    r.raise_for_status()
    return r.json()["token"]


def _hdr(tok):
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def owner_tok():
    return _owner_token()


@pytest.fixture()
def student_id(owner_tok):
    r = requests.post(
        f"{API}/api/students",
        headers=_hdr(owner_tok),
        json={
            "full_name": "Docs Test Student",
            "email": f"docstest-{uuid.uuid4().hex[:8]}@example.com",
        },
    )
    sid = r.json()["id"]
    yield sid
    requests.delete(f"{API}/api/students/{sid}", headers=_hdr(owner_tok))


def test_document_full_lifecycle(owner_tok, student_id):
    # 1. Add doc
    r = requests.post(
        f"{API}/api/students/{student_id}/documents",
        headers=_hdr(owner_tok),
        json={
            "file_name": "passport.pdf",
            "storage_url": "https://drive.google.com/file/d/abc/view",
            "doc_type": "passport",
            "notes": "Front + back scanned",
        },
    )
    assert r.status_code == 200, r.text
    doc = r.json()
    doc_id = doc["id"]
    assert doc["file_name"] == "passport.pdf"
    assert doc["verification_status"] == "pending"
    assert doc["uploaded_by"]

    # 2. List
    r = requests.get(f"{API}/api/students/{student_id}/documents", headers=_hdr(owner_tok))
    assert r.status_code == 200
    docs = r.json()["documents"]
    assert len(docs) == 1
    assert docs[0]["id"] == doc_id

    # 3. Verify
    r = requests.put(
        f"{API}/api/students/{student_id}/documents/{doc_id}",
        headers=_hdr(owner_tok),
        json={"verification_status": "verified"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["verification_status"] == "verified"
    assert r.json()["verified_by"]

    # 4. Delete
    r = requests.delete(
        f"{API}/api/students/{student_id}/documents/{doc_id}",
        headers=_hdr(owner_tok),
    )
    assert r.status_code == 200
    assert r.json()["ok"]

    # 5. Confirm empty
    r = requests.get(f"{API}/api/students/{student_id}/documents", headers=_hdr(owner_tok))
    assert r.json()["documents"] == []


def test_document_rejects_invalid_url(owner_tok, student_id):
    r = requests.post(
        f"{API}/api/students/{student_id}/documents",
        headers=_hdr(owner_tok),
        json={"file_name": "bad.pdf", "storage_url": "javascript:alert(1)"},
    )
    assert r.status_code == 400


def test_document_404_when_student_missing(owner_tok):
    fake = str(uuid.uuid4())
    r = requests.post(
        f"{API}/api/students/{fake}/documents",
        headers=_hdr(owner_tok),
        json={"file_name": "x.pdf", "storage_url": "https://a.example.com/x"},
    )
    assert r.status_code == 404
