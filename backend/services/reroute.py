"""Destination re-routing engine helpers.

`derive_budget_band` / `derive_student_field` normalise a student profile
onto the admin-curated rule keys.

`parse_*_csv` are pure functions that turn a CSV string into (parsed_rows,
skipped_rows) — no DB writes; the caller decides whether to `.execute=True`.
"""
import csv as _csv
import io as _io
from typing import List, Optional

from core.db import db


# ---------- Field / budget derivation -------------------------------

def derive_budget_band(budget_usd: Optional[int]) -> str:
    if budget_usd is None:
        return "Medium"
    if budget_usd < 18000:
        return "Low"
    if budget_usd <= 35000:
        return "Medium"
    return "High"


_FIELD_KEYWORDS = {
    "IT": ["it", "computer", "cs", "data", "software", "ai", "ml", "cyber", "analytics", "information"],
    "Engineering": ["engineering", "mechanical", "civil", "electrical", "electronic", "robotics", "aerospace", "chemical"],
    "Business": ["business", "mba", "marketing", "finance", "management", "commerce", "economics", "accounting"],
    "Medical": ["medical", "medicine", "nursing", "pharm", "health", "dental", "physio", "biotech"],
    "Hospitality": ["hospitality", "tourism", "hotel", "culinary", "event"],
}


def derive_student_field(course_interest: Optional[str]) -> str:
    if not course_interest:
        return "Other"
    ci = course_interest.lower()
    for field, kws in _FIELD_KEYWORDS.items():
        for kw in kws:
            if kw in ci:
                return field
    return "Other"


# ---------- CSV parsing ---------------------------------------------

def _clean_cell(val: Optional[str]) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _parse_float_or_none(val: str) -> Optional[float]:
    val = _clean_cell(val)
    if not val or val == "[VERIFY]":
        return None
    try:
        return float(val)
    except ValueError:
        return None


def _parse_intake_months(val: str) -> List[str]:
    val = _clean_cell(val)
    if not val or val == "[VERIFY]":
        return []
    return [s.strip() for s in val.split(",") if s.strip()]


async def parse_destinations_csv(csv_text: str) -> tuple[List[dict], List[dict]]:
    parsed: List[dict] = []
    skipped: List[dict] = []
    reader = _csv.DictReader(_io.StringIO(csv_text))
    for i, row in enumerate(reader, start=2):
        country_name = _clean_cell(row.get("country_name"))
        if not country_name:
            skipped.append({"row": i, "reason": "country_name is empty"})
            continue
        parsed.append({
            "country_name": country_name,
            "visa_approval_rate": _parse_float_or_none(row.get("visa_approval_rate", "")),
            "tuition_range": _clean_cell(row.get("tuition_range")),
            "post_study_work": _clean_cell(row.get("post_study_work")),
            "intake_months": _parse_intake_months(row.get("intake_months", "")),
            "key_advantages": _clean_cell(row.get("key_advantages")),
            "last_verified_date": _clean_cell(row.get("last_verified_date")),
        })
    return parsed, skipped


async def parse_rules_csv(csv_text: str) -> tuple[List[dict], List[dict]]:
    parsed: List[dict] = []
    skipped: List[dict] = []
    dest_names = {
        d["country_name"]
        for d in await db.destinations.find({}, {"_id": 0, "country_name": 1}).to_list(500)
    }
    reader = _csv.DictReader(_io.StringIO(csv_text))
    for i, row in enumerate(reader, start=2):
        original = _clean_cell(row.get("original_destination"))
        recommended = _clean_cell(row.get("recommended_destination"))
        student_field = _clean_cell(row.get("student_field"))
        budget_band = _clean_cell(row.get("budget_band"))
        if not original or not recommended or not student_field or not budget_band:
            skipped.append({
                "row": i,
                "reason": "missing required column (original_destination / recommended_destination / student_field / budget_band)",
            })
            continue
        if recommended not in dest_names:
            skipped.append({
                "row": i,
                "reason": f"recommended_destination '{recommended}' not in destinations collection. Import destinations first.",
            })
            continue
        scripts = []
        for n in (1, 2, 3):
            obj = _clean_cell(row.get(f"objection_{n}"))
            resp = _clean_cell(row.get(f"response_{n}"))
            if obj and resp:
                scripts.append({"objection": obj, "response": resp})
        parsed.append({
            "original_destination": original,
            "student_field": student_field,
            "budget_band": budget_band,
            "recommended_destination": recommended,
            "reasoning": _clean_cell(row.get("reasoning")),
            "objection_scripts": scripts,
        })
    return parsed, skipped


async def parse_shortlists_csv(csv_text: str) -> tuple[List[dict], List[dict]]:
    parsed: List[dict] = []
    skipped: List[dict] = []
    dest_names = {
        d["country_name"]
        for d in await db.destinations.find({}, {"_id": 0, "country_name": 1}).to_list(500)
    }
    reader = _csv.DictReader(_io.StringIO(csv_text))
    for i, row in enumerate(reader, start=2):
        destination = _clean_cell(row.get("destination"))
        university_name = _clean_cell(row.get("university_name"))
        student_field = _clean_cell(row.get("student_field"))
        if not destination or not university_name or not student_field:
            skipped.append({
                "row": i,
                "reason": "missing required column (destination / university_name / student_field)",
            })
            continue
        if destination not in dest_names:
            skipped.append({
                "row": i,
                "reason": f"destination '{destination}' not in destinations collection. Import destinations first.",
            })
            continue
        parsed.append({
            "destination": destination,
            "student_field": student_field,
            "university_name": university_name,
            "program_type": _clean_cell(row.get("program_type")),
            "intake_deadline": _clean_cell(row.get("intake_deadline")),
            "india_acceptance_notes": _clean_cell(row.get("india_acceptance_notes")),
            "eligibility_summary": _clean_cell(row.get("eligibility_summary")),
        })
    return parsed, skipped
