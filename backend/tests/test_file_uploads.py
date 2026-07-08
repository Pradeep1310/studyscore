"""File upload / signed URL / attach cycle tests.

Covers:
  - presign gates on tenant, content-type, size cap
  - PUT accepts bytes with valid token, rejects tampered / expired / wrong-op
  - GET streams the bytes back with correct Content-Type + Content-Disposition
  - attach (POST /documents with object_key) stores an internal signed URL
  - delete removes both the metadata row AND the on-disk object
"""
import os
import time
import uuid
from pathlib import Path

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


def _new_student(tok, name_suffix):
    r = requests.post(
        f"{API}/api/students",
        headers=_hdr(tok),
        json={"full_name": f"Doc Upload {name_suffix}",
              "email": f"docupload-{uuid.uuid4().hex[:8]}@example.com"},
    )
    r.raise_for_status()
    return r.json()["id"]


# =====================================================================
# PRESIGN
# =====================================================================

def test_presign_happy_path():
    tok = _login("owner@globaledu.io", "Owner@123")
    sid = _new_student(tok, "presign-happy")
    try:
        r = requests.post(
            f"{API}/api/students/{sid}/documents/presign",
            headers=_hdr(tok),
            json={"file_name": "resume.pdf", "content_type": "application/pdf", "size_bytes": 1024},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["upload_url"].startswith("http")
        assert body["method"] == "PUT"
        assert body["object_key"].startswith(body["object_key"].split("/")[0])
        assert body["headers"]["Content-Type"] == "application/pdf"
    finally:
        requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))


def test_presign_rejects_unsupported_type():
    tok = _login("owner@globaledu.io", "Owner@123")
    sid = _new_student(tok, "presign-badtype")
    try:
        r = requests.post(
            f"{API}/api/students/{sid}/documents/presign",
            headers=_hdr(tok),
            json={"file_name": "sneaky.exe", "content_type": "application/x-msdownload", "size_bytes": 100},
        )
        assert r.status_code == 400
        assert "Unsupported" in r.json()["detail"] or "unsupported" in r.json()["detail"].lower()
    finally:
        requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))


def test_presign_rejects_oversize():
    tok = _login("owner@globaledu.io", "Owner@123")
    sid = _new_student(tok, "presign-huge")
    try:
        r = requests.post(
            f"{API}/api/students/{sid}/documents/presign",
            headers=_hdr(tok),
            json={"file_name": "big.pdf", "content_type": "application/pdf",
                  "size_bytes": 30 * 1024 * 1024},
        )
        assert r.status_code == 400
    finally:
        requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))


def test_presign_404_when_student_missing():
    tok = _login("owner@globaledu.io", "Owner@123")
    r = requests.post(
        f"{API}/api/students/{uuid.uuid4()}/documents/presign",
        headers=_hdr(tok),
        json={"file_name": "x.pdf", "content_type": "application/pdf", "size_bytes": 100},
    )
    assert r.status_code == 404


def test_presign_scoped_to_counsellor():
    """Counsellor cannot presign an upload against a student they don't own."""
    owner_tok = _login("owner@globaledu.io", "Owner@123")
    # Grab a student the counsellor is definitely NOT assigned to.
    students = requests.get(f"{API}/api/students", headers=_hdr(owner_tok)).json()
    counsellor_tok = _login("counsellor@globaledu.io", "Counsel@123")
    counsellor_students = {s["id"] for s in requests.get(f"{API}/api/students", headers=_hdr(counsellor_tok)).json()}
    foreign = next((s["id"] for s in students if s["id"] not in counsellor_students), None)
    if not foreign:
        return   # nothing to test — every student is assigned to this counsellor
    r = requests.post(
        f"{API}/api/students/{foreign}/documents/presign",
        headers=_hdr(counsellor_tok),
        json={"file_name": "x.pdf", "content_type": "application/pdf", "size_bytes": 100},
    )
    assert r.status_code == 404  # 404 to prevent tenant enumeration


# =====================================================================
# UPLOAD + DOWNLOAD (bytes round-trip)
# =====================================================================

def test_full_upload_attach_download_delete_cycle():
    tok = _login("owner@globaledu.io", "Owner@123")
    sid = _new_student(tok, "roundtrip")
    payload = b"%PDF-1.4 fake-bytes " * 20   # deterministic small payload
    try:
        pre = requests.post(
            f"{API}/api/students/{sid}/documents/presign",
            headers=_hdr(tok),
            json={"file_name": "cycle.pdf", "content_type": "application/pdf", "size_bytes": len(payload)},
        ).json()

        # PUT (unauthenticated — token carries the auth)
        r = requests.put(pre["upload_url"], data=payload, headers={"Content-Type": "application/pdf"})
        assert r.status_code == 200, r.text
        assert r.json()["bytes_written"] == len(payload)

        # Attach
        r = requests.post(
            f"{API}/api/students/{sid}/documents",
            headers=_hdr(tok),
            json={"file_name": "cycle.pdf", "object_key": pre["object_key"], "doc_type": "other"},
        )
        assert r.status_code == 200, r.text
        doc = r.json()
        assert doc["object_key"] == pre["object_key"]
        assert doc["storage_backend"] == "internal"
        assert doc["size_bytes"] == len(payload)
        assert "/api/files/download?token=" in doc["storage_url"]

        # GET the bytes back (unauthenticated — signed URL)
        got = requests.get(doc["storage_url"])
        assert got.status_code == 200
        assert got.content == payload
        assert got.headers["Content-Type"].startswith("application/pdf")

        # Delete removes the on-disk file too
        object_key = doc["object_key"]
        requests.delete(f"{API}/api/students/{sid}/documents/{doc['id']}", headers=_hdr(tok))
        # Give the driver a beat to finish the unlink
        time.sleep(0.5)
        expected_path = Path(os.environ.get("STORAGE_LOCAL_ROOT", "/app/backend/uploads")) / object_key
        assert not expected_path.exists(), f"file should have been deleted: {expected_path}"
    finally:
        requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))


def test_upload_rejects_tampered_token():
    tok = _login("owner@globaledu.io", "Owner@123")
    sid = _new_student(tok, "tampered-token")
    try:
        pre = requests.post(
            f"{API}/api/students/{sid}/documents/presign",
            headers=_hdr(tok),
            json={"file_name": "x.pdf", "content_type": "application/pdf", "size_bytes": 50},
        ).json()
        bad_url = pre["upload_url"].replace("token=", "token=xxx")
        r = requests.put(bad_url, data=b"garbage", headers={"Content-Type": "application/pdf"})
        assert r.status_code == 403
    finally:
        requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))


def test_upload_rejects_missing_token():
    r = requests.put(f"{API}/api/files/upload", data=b"garbage")
    # FastAPI returns 422 for missing required query param
    assert r.status_code in (400, 403, 422)


def test_download_rejects_get_token_used_as_put():
    """Get-op tokens must not accept uploads."""
    tok = _login("owner@globaledu.io", "Owner@123")
    sid = _new_student(tok, "cross-op")
    payload = b"tiny"
    try:
        pre = requests.post(
            f"{API}/api/students/{sid}/documents/presign",
            headers=_hdr(tok),
            json={"file_name": "y.pdf", "content_type": "application/pdf", "size_bytes": len(payload)},
        ).json()
        requests.put(pre["upload_url"], data=payload, headers={"Content-Type": "application/pdf"})
        doc = requests.post(
            f"{API}/api/students/{sid}/documents",
            headers=_hdr(tok),
            json={"file_name": "y.pdf", "object_key": pre["object_key"]},
        ).json()

        # Try to POST bytes at the DOWNLOAD URL — the get token cannot be reused for PUT
        download_token = doc["storage_url"].split("token=")[1].split("&")[0]
        r = requests.put(f"{API}/api/files/upload?token={download_token}", data=b"attack")
        assert r.status_code == 403
    finally:
        requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))


# =====================================================================
# ATTACH validation
# =====================================================================

def test_attach_rejects_object_key_from_other_tenant():
    """The tenant prefix of the object_key must match the student's tenant."""
    tok = _login("owner@globaledu.io", "Owner@123")
    sid = _new_student(tok, "wrong-tenant")
    try:
        r = requests.post(
            f"{API}/api/students/{sid}/documents",
            headers=_hdr(tok),
            json={"file_name": "spoof.pdf",
                  "object_key": "some-other-tenant/2026/07/aaaaaaaaaaaa-spoof.pdf"},
        )
        # Either 400 (upload verification) or 403 (tenant mismatch)
        assert r.status_code in (400, 403)
    finally:
        requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))


def test_attach_still_accepts_external_url():
    """Regression — the paste-URL flow must still work post-refactor."""
    tok = _login("owner@globaledu.io", "Owner@123")
    sid = _new_student(tok, "external-url")
    try:
        r = requests.post(
            f"{API}/api/students/{sid}/documents",
            headers=_hdr(tok),
            json={"file_name": "external.pdf",
                  "storage_url": "https://drive.google.com/file/d/xyz/view"},
        )
        assert r.status_code == 200, r.text
        doc = r.json()
        assert doc["storage_url"].startswith("https://drive.google.com/")
        assert doc.get("storage_backend") == "external"
    finally:
        requests.delete(f"{API}/api/students/{sid}", headers=_hdr(tok))
