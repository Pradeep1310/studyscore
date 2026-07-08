"""Destination re-routing engine models — the 3 admin-curated KB collections."""
from typing import Literal, List
from pydantic import BaseModel


class DestinationModel(BaseModel):
    country_name: str
    visa_approval_rate: float | None = None
    tuition_range: str = ""
    post_study_work: str = ""
    intake_months: List[str] = []
    key_advantages: str = ""
    last_verified_date: str = ""


class ObjectionScript(BaseModel):
    objection: str
    response: str


class ReroutingRuleModel(BaseModel):
    original_destination: str
    student_field: str
    budget_band: str
    recommended_destination: str
    reasoning: str = ""
    objection_scripts: List[ObjectionScript] = []


class UniversityShortlistModel(BaseModel):
    destination: str
    student_field: str
    university_name: str
    program_type: str = ""
    intake_deadline: str = ""
    india_acceptance_notes: str = ""
    eligibility_summary: str = ""


class RerouteCSVImportRequest(BaseModel):
    csv_text: str
    execute: bool = False


class ReengagementMessageRequest(BaseModel):
    rule_id: str
    channel: Literal["whatsapp", "email"] = "whatsapp"
