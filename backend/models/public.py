"""Public webhook request body."""
from typing import Optional
from pydantic import BaseModel


class PublicLeadRequest(BaseModel):
    full_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    country_interest: Optional[str] = None
    course_interest: Optional[str] = None
    budget_usd: Optional[int] = None
    notes: Optional[str] = None
    source: Optional[str] = "website"
    # Anti-spam honeypot — legitimate forms leave this empty. Bots that
    # fill every input trip it and get silently 200'd without creating a lead.
    website: Optional[str] = None
