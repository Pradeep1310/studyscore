"""Invite-email flow: send success/failure honesty, resend, accept.

The Team UI used to post /team/users with a temp password and send no
email. It now posts /team/invite; these tests pin the backend contract
the UI relies on: invite_email_sent in the response, a warning (not
silent success) when sending fails, pending state kept for resend,
old links invalidated on resend, and accept clearing pending.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.fake_db import FakeDB
from core.security import get_current_user
import routes.auth as auth_mod
import routes.team as team_mod

OWNER = {"id": "u1", "tenant_id": "t1", "full_name": "Owner", "role": "agency_owner"}


@pytest.fixture()
def env(monkeypatch):
    db = FakeDB()
    for m in (auth_mod, team_mod):
        monkeypatch.setattr(m, "db", db)

    async def no_cap(t):
        return None
    monkeypatch.setattr(team_mod, "enforce_counsellors_cap", no_cap)

    sent = []
    state = {"ok": True}

    def fake_send(to, subject, body):
        sent.append((to, subject, body))
        return state["ok"]

    monkeypatch.setattr(team_mod, "send_email", fake_send)
    monkeypatch.setattr(auth_mod, "send_email", fake_send)
    app = FastAPI()
    app.include_router(auth_mod.router)
    app.include_router(team_mod.router)
    app.dependency_overrides[get_current_user] = lambda: OWNER
    return TestClient(app), db, sent, state


def _token_from(sent):
    return sent[-1][2].split("token=")[1].split()[0].strip()


def test_invite_sends_email_and_accept_clears_pending(env):
    client, db, sent, _ = env
    r = client.post("/team/invite", json={
        "full_name": "Counsellor One", "email": "c@x.io", "role": "counsellor"})
    assert r.status_code == 200
    body = r.json()
    assert body["is_active"] is False
    assert body["invite_pending"] is True
    assert body["invite_email_sent"] is True
    assert "warning" not in body
    assert len(sent) == 1 and sent[0][0] == "c@x.io"
    assert "/accept-invite?token=" in sent[0][2]
    assert "72 hours" in sent[0][2]

    token = _token_from(sent)
    assert client.post("/auth/accept-invite", json={
        "token": token, "password": "counsellor1"}).status_code == 200
    user = db.users.docs[0]
    assert user["is_active"] is True and user["invite_pending"] is False
    assert client.post("/auth/login", json={
        "email": "c@x.io", "password": "counsellor1"}).status_code == 200
    # No longer pending: resend must refuse.
    assert client.post(
        f"/team/users/{body['id']}/resend-invite").status_code == 400


def test_invite_email_failure_is_honest_and_resend_recovers(env):
    client, db, sent, state = env
    state["ok"] = False
    r = client.post("/team/invite", json={
        "full_name": "Manager One", "email": "m@x.io", "role": "manager"})
    assert r.status_code == 200
    body = r.json()
    # Not silent success: failure is explicit, pending user kept for resend.
    assert body["invite_email_sent"] is False
    assert "could not be sent" in body["warning"]
    assert body["invite_pending"] is True and body["is_active"] is False
    old_token = _token_from(sent)

    state["ok"] = True
    r2 = client.post(f"/team/users/{body['id']}/resend-invite")
    assert r2.status_code == 200
    assert r2.json()["invite_email_sent"] is True
    new_token = _token_from(sent)
    assert new_token != old_token
    # Old link invalidated, new link works.
    assert client.post("/auth/accept-invite", json={
        "token": old_token, "password": "managerpass1"}).status_code == 400
    assert client.post("/auth/accept-invite", json={
        "token": new_token, "password": "managerpass1"}).status_code == 200


def test_invite_duplicate_email_and_role_validation(env):
    client, db, sent, _ = env
    payload = {"full_name": "Staff One", "email": "s@x.io", "role": "staff"}
    assert client.post("/team/invite", json=payload).status_code == 200
    dup = client.post("/team/invite", json=payload)
    assert dup.status_code == 400
    assert dup.json()["detail"] == "Email already registered"
    bad_role = client.post("/team/invite", json={
        "full_name": "X", "email": "x@x.io", "role": "agency_owner"})
    assert bad_role.status_code == 422
    assert len(sent) == 1  # neither failure sent an email


def test_resend_unknown_or_foreign_user_404(env):
    client, db, sent, _ = env
    assert client.post("/team/users/nope/resend-invite").status_code == 404
    db.users.docs.append({
        "id": "foreign", "tenant_id": "t2", "email": "f@x.io",
        "full_name": "Foreign", "role": "counsellor", "is_active": False,
        "invite_pending": True, "password_hash": "x"})
    assert client.post("/team/users/foreign/resend-invite").status_code == 404
    assert sent == []
