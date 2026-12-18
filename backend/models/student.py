from datetime import date, datetime
from typing import Literal, Optional
from pydantic import BaseModel

def compute_is_minor(date_of_birth: Optional[str]) -> Optional[bool]:
    """
    Return True if date_of_birth (format YYYY-MM-DD) indicates under 18 today.
    Returns None when date_of_birth is missing or unparseable — callers must
    treat None as 'age unknown', never as 'confirmed adult'.
    """
    if not date_of_birth:
        return None
    try:
        dob = datetime.strptime(date_of_birth, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None
    
    today = date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return age < 18


class StudentCreate(BaseModel):
    full_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    country_interest: Optional[str] = None
    course_interest: Optional[str] = None
    budget_usd: Optional[int] = None
    segment: Literal['hot', 'warm', 'cold', 'lost'] = 'warm'
    stage: Literal['inquiry', 'shortlisting', 'applying', 'offer', 'visa', 'enrolled'] = 'inquiry'
    notes: Optional[str] = None
    last_contact_at: Optional[str] = None
    source: Optional[str] = 'manual'
    date_of_birth: Optional[str] = None


class StudentUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    country_interest: Optional[str] = None
    course_interest: Optional[str] = None
    budget_usd: Optional[int] = None
    segment: Optional[Literal['hot', 'warm', 'cold', 'lost']] = None
    stage: Optional[Literal['inquiry', 'shortlisting', 'applying', 'offer', 'visa', 'enrolled']] = None
    notes: Optional[str] = None
    last_contact_at: Optional[str] = None
    date_of_birth: Optional[str] = None
    segment_locked: Optional[bool] = None  # manual override: auto-dormancy skips


class StudentDocumentCreate(BaseModel):
    file_name: str
    storage_url: Optional[str] = None
    object_key: Optional[str] = None
    doc_type: Literal[
        'passport', 'transcript', 'sop', 'lor', 'financial', 
        'test_score', 'offer_letter', 'visa', 'other'
    ] = 'other'
    notes: Optional[str] = None
    size_bytes: Optional[int] = None
    content_type: Optional[str] = None


class StudentDocumentUpdate(BaseModel):
    verification_status: Optional[Literal['pending', 'verified', 'rejected']] = None
    notes: Optional[str] = None
    file_name: Optional[str] = None


class KanbanMove(BaseModel):
    student_id: str
    dimension: Literal['segment', 'stage']
    value: str


class AssignRequest(BaseModel):
    user_id: Optional[str] = None


class CSVImportRequest(BaseModel):
    csv_text: str


class RecoveryScoreRequest(BaseModel):
    student_id: str


class MarketingConsentRequest(BaseModel):
    granted: bool
    version: Optional[str] = None
    source: Optional[str] = "crm"
