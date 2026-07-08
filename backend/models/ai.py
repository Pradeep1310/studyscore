"""AI Counsellor request model."""
from typing import Literal, Optional
from pydantic import BaseModel


class AICounsellorRequest(BaseModel):
    student_id: str
    task: Literal["recommend", "whatsapp", "email", "objection", "next_action"]
    extra_context: Optional[str] = None
