"""AI provider failures must never leak raw provider errors to users.

Regression for 2026-12-19 live testing: an invalid Anthropic key put
`invalid x-api-key` + request_id straight into the counsellor's screen.
Every AI route must return only the friendly AI_UNAVAILABLE_MESSAGE;
detail stays in server logs (logger.exception in each route).
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tests.fake_db import FakeDB  # noqa: E402
from core.security import get_current_user  # noqa: E402
from services.ai import AI_UNAVAILABLE_MESSAGE  # noqa: E402
import routes.ai as ai_module  # noqa: E402
import routes.recovery as recovery_module  # noqa: E402
import routes.students as students_module  # noqa: E402

RAW = "Error code: 401 - invalid x-api-key request_id=req_secret123"
USER = {"id": "u1", "tenant_id": "t1", "full_name": "Test", "role": "agency_owner"}
STUDENT = {
    "id": "s1", "tenant_id": "t1", "full_name": "Divya",
    "segment": "cold", "stage": "inquiry", "timeline": [],
}


def _client(monkeypatch, module):
    db = FakeDB()
    db.students.docs.append(dict(STUDENT))
    monkeypatch.setattr(module, "db", db)
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_current_user] = lambda: USER
    return TestClient(app, raise_server_exceptions=False)


def _boom(*args, **kwargs):
    raise RuntimeError(RAW)


async def _boom_async(*args, **kwargs):
    raise RuntimeError(RAW)


def _assert_friendly(resp):
    assert resp.status_code == 502
    body = resp.text
    assert AI_UNAVAILABLE_MESSAGE in body
    for leak in ("x-api-key", "request_id", "req_secret123", "401", "Anthropic"):
        assert leak not in body


def test_ai_counsellor_masks_provider_error(monkeypatch):
    monkeypatch.setattr(ai_module, "run_counsellor_task", _boom_async)
    client = _client(monkeypatch, ai_module)
    resp = client.post("/ai/counsellor", json={"student_id": "s1", "task": "recommend"})
    _assert_friendly(resp)


def test_recovery_score_masks_provider_error(monkeypatch):
    monkeypatch.setattr(students_module, "compute_recovery_score", _boom_async)
    client = _client(monkeypatch, students_module)
    resp = client.post("/students/s1/recovery-score")
    _assert_friendly(resp)


def test_batch_score_all_failed_is_friendly_502(monkeypatch):
    monkeypatch.setattr(recovery_module, "compute_recovery_score", _boom_async)
    client = _client(monkeypatch, recovery_module)
    resp = client.post("/recovery/batch-score")
    _assert_friendly(resp)
