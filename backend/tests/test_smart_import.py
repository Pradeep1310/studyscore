"""Smart student import: an agent's own sheet, not our exact headers.

Pins: synonym mapping on messy headers/order/extra columns, TSV paste
(Sheets copy-paste), .xlsx upload parsing (stdlib), duplicate preview
(existing + within-file), counsellor matching by name/email, plan cap,
and the legacy exact-header CSV endpoint still working.
"""
import io
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.fake_db import FakeDB, FakeCollection
from core.security import get_current_user
from services import smart_import
import routes.students as students_mod
import services.billing as billing_mod
import services.dedup as dedup_mod
import services.routing as routing_mod

OWNER = {"id": "u1", "tenant_id": "t1", "full_name": "Owner",
         "role": "agency_owner"}

MESSY_TSV = (
    "S.No\tMobile No.\tStudent Name\tDestination\tRemarks\tCounsellor\t"
    "Email ID\tCourse\tStatus\tBudget\tIELTS\n"
    "1\t9876543210\tAarav Mehta\tUnited Kingdom\tOffer received\t"
    "Counsellor One\taarav@example.com\tMSc Finance\tOffer Received\t"
    "35000\t7.5\n"
    "2\t+91 98111 22222\tPriya Nair\tCanada\tVisa filed\t"
    "c2@agency.example\tpriya@example.com\tMS Data Science\t"
    "Visa Filed\t15 lakh\t7.0\n"
    "3\t9000000001\tGhost Lead\tUSA\tNo counsellor match\tNobody Here\t"
    "ghost@example.com\tMBA\tNew Lead\t30k\t6.5\n"
)


@pytest.fixture()
def env(monkeypatch):
    db = FakeDB()
    db.routing_rules = FakeCollection()
    for m in (students_mod, billing_mod, dedup_mod, routing_mod):
        monkeypatch.setattr(m, "db", db)
    db.tenants.docs.append({"id": "t1", "plan": "pro"})
    db.users.docs.extend([
        {"id": "u1", "tenant_id": "t1", "full_name": "Owner",
         "email": "owner@agency.example", "role": "agency_owner",
         "is_active": True},
        {"id": "c1", "tenant_id": "t1", "full_name": "Counsellor One",
         "email": "c1@agency.example", "role": "counsellor",
         "is_active": True},
        {"id": "c2", "tenant_id": "t1", "full_name": "Counsellor Two",
         "email": "c2@agency.example", "role": "counsellor",
         "is_active": True},
    ])
    app = FastAPI()
    app.include_router(students_mod.router)
    app.dependency_overrides[get_current_user] = lambda: OWNER
    return TestClient(app), db


def test_detect_mapping_messy_headers():
    headers = ["S.No", "Mobile No.", "Student Name", "Destination",
               "Remarks", "Counsellor", "Email ID", "Course", "Status",
               "Budget", "IELTS", "Counsellor Email", "WhatsApp Number"]
    assert smart_import.detect_mapping(headers) == [
        None, "phone", "full_name", "country_interest", "notes",
        "assigned_to", "email", "course_interest", "stage", "budget_usd",
        None, None, None,  # fields claimed once; agent can re-point in UI
    ]
    # Exact legacy headers still map 1:1.
    legacy = ["full_name", "email", "country_interest", "course_interest",
              "budget_usd", "segment", "stage", "notes"]
    assert smart_import.detect_mapping(legacy) == legacy


def test_parse_tsv_and_title_row_and_values():
    headers, rows = smart_import.parse_delimited_text(
        "Leads Jan 2026\n" + MESSY_TSV)
    assert headers[2] == "Student Name" and len(rows) == 3
    mapping = smart_import.detect_mapping(headers)
    first = smart_import.row_to_student(rows[0], mapping)
    assert first["full_name"] == "Aarav Mehta"
    assert first["stage"] == "offer" and first["budget_usd"] == 35000
    second = smart_import.row_to_student(rows[1], mapping)
    assert second["budget_usd"] == 1_500_000  # 15 lakh
    assert smart_import.parse_budget("$30,000") == 30000
    assert smart_import.parse_budget("30k") == 30000
    assert smart_import.parse_dob("14/03/2004") == "2004-03-14"
    assert smart_import.parse_dob("38000") == "2004-01-14"  # Excel serial


def _make_xlsx() -> bytes:
    shared = ["Student Name", "Mobile No.", "Destination", "Aarav Mehta",
              "United Kingdom"]
    sst = ('<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats'
           '.org/spreadsheetml/2006/main">'
           + "".join(f"<si><t>{s}</t></si>" for s in shared) + "</sst>")
    sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.'
             'openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c>'
             '<c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
             '<row r="2"><c r="A2" t="s"><v>3</v></c>'
             '<c r="B2"><v>9876543210</v></c>'
             '<c r="C2" t="s"><v>4</v></c></row>'
             "</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", sst)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def test_parse_xlsx_stdlib():
    headers, rows = smart_import.parse_upload("leads.xlsx", _make_xlsx())
    assert headers == ["Student Name", "Mobile No.", "Destination"]
    assert rows == [["Aarav Mehta", "9876543210", "United Kingdom"]]
    with pytest.raises(ValueError):
        smart_import.parse_upload("leads.pdf", b"%PDF")


def test_preview_commit_counsellor_assignment(env):
    client, db = env
    r = client.post("/students/import/preview", json={"text": MESSY_TSV})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["validation"]["ready"] == 3
    assert body["validation"]["counsellor_matched"] == 2
    assert body["validation"]["counsellor_unmatched"] == 1

    r = client.post("/students/import/commit", json={
        "headers": body["headers"], "rows": body["rows"],
        "mapping": body["mapping"], "default_assigned_to": "unassigned"})
    assert r.status_code == 200, r.text
    assert r.json() == {"created": 3, "duplicates": 0, "errors": []}
    by_name = {s["full_name"]: s for s in db.students.docs}
    # Matched by counsellor name, then by counsellor email; unmatched
    # stays unassigned under the owner's chosen default.
    assert by_name["Aarav Mehta"]["assigned_to"] == "c1"
    assert by_name["Priya Nair"]["assigned_to"] == "c2"
    assert by_name["Ghost Lead"]["assigned_to"] is None
    assert by_name["Aarav Mehta"]["tenant_id"] == "t1"
    assert by_name["Priya Nair"]["stage"] == "visa"


def test_duplicate_preview_and_commit(env):
    client, db = env
    db.students.docs.append({
        "id": "existing", "tenant_id": "t1", "full_name": "Old Aarav",
        "email": "aarav@example.com", "phone": None})
    text = ("Student Name,Email,Mobile\n"
            "Aarav Mehta,aarav@example.com,9876543210\n"
            "New One,new@example.com,9000000002\n"
            "New One Again,NEW@example.com,9000000003\n"
            ",noname@example.com,9000000004\n")
    r = client.post("/students/import/preview", json={"text": text})
    v = r.json()["validation"]
    assert (v["ready"], v["duplicates"], v["errors"]) == (1, 2, 1)
    body = r.json()
    r = client.post("/students/import/commit", json={
        "headers": body["headers"], "rows": body["rows"],
        "mapping": body["mapping"], "default_assigned_to": "unassigned"})
    assert r.json()["created"] == 1 and r.json()["duplicates"] == 2
    assert len(db.students.docs) == 2


def test_plan_cap_and_legacy_csv(env):
    client, db = env
    db.tenants.docs[0]["plan"] = "free"  # 50-student cap
    for i in range(49):
        db.students.docs.append({
            "id": f"s{i}", "tenant_id": "t1", "full_name": f"S{i}",
            "email": f"s{i}@example.com", "phone": None})
    legacy = ("full_name,email,country_interest,course_interest,"
              "budget_usd,segment\n"
              "One More,one@example.com,Canada,MBA,30000,warm\n"
              "Over Cap,over@example.com,Canada,MBA,30000,warm\n")
    r = client.post("/students/import", json={"csv_text": legacy})
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 1
    assert any("plan cap" in e for e in r.json()["errors"])
    created = [s for s in db.students.docs if s["full_name"] == "One More"]
    assert created and created[0]["segment"] == "warm"


def test_preview_file_xlsx_endpoint(env):
    client, _db = env
    r = client.post(
        "/students/import/preview-file",
        files={"file": ("leads.xlsx", _make_xlsx(),
                        "application/vnd.openxmlformats-officedocument"
                        ".spreadsheetml.sheet")})
    assert r.status_code == 200, r.text
    assert r.json()["mapping"] == ["full_name", "phone", "country_interest"]
    assert r.json()["validation"]["ready"] == 1
