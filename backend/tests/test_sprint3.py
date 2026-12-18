"""Sprint 3: S3 storage, auto-dormancy, super-admin metadata-only,
forgot-password/invite/deactivate, CORS default."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.fake_db import FakeDB
from core.security import get_current_user, hash_password
from core.tenancy import tenant_filter, student_query_filter
import core.tenancy as tenancy
import routes.auth as auth_mod
import routes.team as team_mod
import routes.students as students_mod
from services.storage import S3Driver
from services.dormancy import run_dormancy_once, target_segment

OWNER = {"id": "u1", "tenant_id": "t1", "full_name": "Owner", "role": "agency_owner"}
ADMIN = {"id": "a1", "tenant_id": None, "full_name": "Admin", "role": "super_admin"}


class FakeS3:
    def __init__(self): self.calls = []
    def generate_presigned_url(self, op, Params, ExpiresIn):
        self.calls.append((op, Params, ExpiresIn))
        return f"https://bucket.example/{Params['Key']}?op={op}"
    def head_object(self, Bucket, Key): return {"ContentLength": 123, "ContentType": "application/pdf"}
    def delete_object(self, Bucket, Key): self.calls.append(("delete", Key))


def test_s3_driver_presign_and_tenant_guard():
    fake = FakeS3()
    d = S3Driver(bucket="b", client=fake)
    up = d.generate_presigned_upload(tenant_id="t1", filename="passport.pdf",
                                     content_type="application/pdf", size=100)
    assert up["object_key"].startswith("t1/") and up["method"] == "PUT"
    assert fake.calls[0][1]["ContentType"] == "application/pdf"
    url = d.generate_presigned_download(object_key=up["object_key"], tenant_id="t1")
    assert "op=get_object" in url
    with pytest.raises(ValueError):
        d.generate_presigned_download(object_key="t2/x.pdf", tenant_id="t1")
    with pytest.raises(ValueError):
        d.generate_presigned_upload(tenant_id="t1", filename="x.exe",
                                    content_type="application/x-msdownload", size=10)
    assert d.verify_uploaded(up["object_key"])["size"] == 123


def test_s3_misconfigured_fails_clearly(monkeypatch):
    monkeypatch.delenv("S3_BUCKET", raising=False)
    with pytest.raises(RuntimeError, match="S3_BUCKET"):
        S3Driver()


def test_dormancy_thresholds_and_lock_and_idempotent(monkeypatch):
    db = FakeDB()
    monkeypatch.setattr(tenancy, "db", db)
    now = datetime.now(timezone.utc)
    def stu(i, days, seg="warm", locked=False, consent=True, minor=False):
        return {"id": i, "tenant_id": "t1", "full_name": i, "segment": seg,
                "stage": "inquiry", "segment_locked": locked, "is_minor": minor,
                "marketing_consent": {"granted": consent},
                "last_contact_at": (now - timedelta(days=days)).isoformat(),
                "timeline": []}
    db.students.docs = [stu("a", 35), stu("b", 95, seg="cold"),
                        stu("c", 95, locked=True), stu("d", 5),
                        stu("e", 95, seg="lost")]
    r = asyncio.run(run_dormancy_once(db, now=now))
    by = {s["id"]: s["segment"] for s in db.students.docs}
    assert by == {"a": "cold", "b": "lost", "c": "warm", "d": "warm", "e": "lost"}
    assert r["changed"] == 2 and r["skipped_locked"] == 1
    r2 = asyncio.run(run_dormancy_once(db, now=now))  # idempotent
    assert r2["changed"] == 0
    assert target_segment(29) is None and target_segment(30) == "cold"
    assert target_segment(60) == "lost" and target_segment(90) == "lost"
    assert len(db.activity_logs.docs) == 2


def test_super_admin_metadata_only():
    assert tenant_filter(ADMIN)["tenant_id"] != "t1"
    assert student_query_filter(ADMIN)["tenant_id"] == tenant_filter(ADMIN)["tenant_id"]
    assert tenant_filter(OWNER) == {"tenant_id": "t1"}


@pytest.fixture()
def env(monkeypatch):
    db = FakeDB()
    for m in (auth_mod, team_mod, students_mod):
        monkeypatch.setattr(m, "db", db)
    monkeypatch.setattr(tenancy, "db", db)
    sent = []
    monkeypatch.setattr(auth_mod, "send_email", lambda *a: sent.append(a) or True)
    monkeypatch.setattr(team_mod, "send_email", lambda *a: sent.append(a) or True)
    app = FastAPI()
    app.include_router(auth_mod.router); app.include_router(team_mod.router)
    app.include_router(students_mod.router)
    app.dependency_overrides[get_current_user] = lambda: OWNER
    return TestClient(app), db, sent, app


def test_super_admin_cannot_read_students(env):
    client, db, _, app = env
    db.students.docs = [{"id": "s1", "tenant_id": "t1", "full_name": "Stu",
                         "segment": "warm", "stage": "inquiry", "timeline": []}]
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    assert client.get("/students").json() == []
    assert client.get("/students/s1").status_code == 404


def test_forgot_reset_no_enumeration_single_use(env):
    client, db, sent, _ = env
    db.users.docs = [{"id": "u1", "tenant_id": "t1", "email": "o@x.io",
                      "full_name": "O", "role": "agency_owner",
                      "password_hash": hash_password("oldpassword1")}]
    r1 = client.post("/auth/forgot-password", json={"email": "o@x.io"})
    r2 = client.post("/auth/forgot-password", json={"email": "ghost@x.io"})
    assert r1.json() == r2.json() and len(sent) == 1
    token = sent[0][2].split("token=")[1].split()[0]
    assert db.password_resets.docs[0]["token_hash"] != token  # hashed at rest
    assert client.post("/auth/reset-password",
                       json={"token": token, "new_password": "newpassword1"}).status_code == 200
    assert client.post("/auth/reset-password",
                       json={"token": token, "new_password": "anotherpass1"}).status_code == 400
    assert client.post("/auth/login",
                       json={"email": "o@x.io", "password": "newpassword1"}).status_code == 200


def test_invite_accept_and_deactivate(env, monkeypatch):
    client, db, sent, _ = env
    async def no_cap(t): return None
    monkeypatch.setattr(team_mod, "enforce_counsellors_cap", no_cap)
    r = client.post("/team/invite", json={"full_name": "C", "email": "c@x.io", "role": "counsellor"})
    assert r.status_code == 200 and r.json()["is_active"] is False
    token = sent[-1][2].split("token=")[1].strip()
    assert client.post("/auth/accept-invite",
                       json={"token": token, "password": "counsellor1"}).status_code == 200
    assert client.post("/auth/login",
                       json={"email": "c@x.io", "password": "counsellor1"}).status_code == 200
    uid = r.json()["id"]
    assert client.post(f"/team/users/{uid}/deactivate").json()["is_active"] is False
    assert client.post("/auth/login",
                       json={"email": "c@x.io", "password": "counsellor1"}).status_code == 403
    assert client.post(f"/team/users/{uid}/reactivate").json()["is_active"] is True


def test_cors_default_not_wildcard():
    from core.config import CORS_ORIGINS
    assert "*" not in CORS_ORIGINS and "https://enrolpulse.com" in CORS_ORIGINS
