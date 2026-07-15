"""Shared pytest fixtures for the Commission Case Platform test suite.Strategy: import the REAL routes.commission module (so tests exercise theactual production route/validation/business logic, not a reimplementation),but swap out its database handle and clock via monkeypatch, and overridethe auth dependency via FastAPI's own dependency_overrides mechanism.`require_roles(*roles)` internally depends on `get_current_user` (seecore/security.py), so overriding get_current_user alone correctly coversevery route in this router, whether it depends on get_current_userdirectly or via require_roles."""

import sys
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

# Ensure `backend/` (this file's parent's parent) is on sys.path so
# `import routes.commission` etc. resolve the same way they do in
# production (server.py runs with backend/ as its working directory).
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.fake_db import FakeDB, DeterministicClock  # noqa: E402
from core.security import get_current_user  # noqa: E402
import routes.commission as commission_module  # noqa: E402


TEST_USER = {
    "id": "user-1",
    "tenant_id": "tenant-1",
    "full_name": "Test User",
    "role": "agency_owner",
}


def _override_get_current_user():
    return TEST_USER


@pytest.fixture()
def fake_db(monkeypatch):
    """A fresh in-memory database for every test, with the module's `db`
    name (as imported into routes.commission) swapped to point at it.
    """
    db = FakeDB()
    monkeypatch.setattr(commission_module, "db", db)

    clock = DeterministicClock()
    monkeypatch.setattr(commission_module, "now_iso", clock.now_iso)

    return db


@pytest.fixture()
def client(fake_db):
    app = FastAPI()
    app.include_router(commission_module.router)
    app.dependency_overrides[get_current_user] = _override_get_current_user

    return TestClient(app)
