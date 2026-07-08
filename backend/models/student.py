"""Student-related request models."""
from typing import Literal, Optional
from pydantic import BaseModel


class StudentCreate(BaseModel):
    full_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    country_interest: Optional[str] = None
    course_interest: Optional[str] = None
    budget_usd: Optional[int] = None
    segment: Literal["hot", "warm", "cold", "lost"] = "warm"
    stage: Literal["inquiry", "shortlisting", "applying", "offer", "visa", "enrolled"] = "inquiry"
    notes: Optional[str] = None
    last_contact_at: Optional[str] = None
    source: Optional[str] = "manual"


class StudentUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    country_interest: Optional[str] = None
    course_interest: Optional[str] = None
    budget_usd: Optional[int] = None
    segment: Optional[Literal["hot", "warm", "cold", "lost"]] = None
    stage: Optional[Literal["inquiry", "shortlisting", "applying", "offer", "visa", "enrolled"]] = None
    notes: Optional[str] = None
    last_contact_at: Optional[str] = None


class StudentDocumentCreate(BaseModel):
    file_name: str
    # Either supply a fully-qualified storage URL (Google Drive, Dropbox, …)
    # OR an object_key returned by the presign endpoint. `object_key` wins
    # if both are provided; the server generates the download URL itself.
    storage_url: Optional[str] = None
    object_key: Optional[str] = None
    doc_type: Literal[
        "passport", "transcript", "sop", "lor", "financial",
        "test_score", "offer_letter", "visa", "other",
    ] = "other"
    notes: Optional[str] = None
    size_bytes: Optional[int] = None
    content_type: Optional[str] = None


class StudentDocumentUpdate(BaseModel):
    verification_status: Optional[Literal["pending", "verified", "rejected"]] = None
    notes: Optional[str] = None
    file_name: Optional[str] = None


class KanbanMove(BaseModel):
    student_id: str
    dimension: Literal["segment", "stage"]
    value: str


class AssignRequest(BaseModel):
    user_id: Optional[str] = None  # null to unassign


class CSVImportRequest(BaseModel):
    csv_text: str


class RecoveryScoreRequest(BaseModel):
    student_id: str
