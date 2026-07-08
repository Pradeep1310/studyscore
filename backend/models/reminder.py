"""Reminder request models."""
from typing import Optional
from pydantic import BaseModel


class ReminderCreate(BaseModel):
    student_id: str
    due_at: str   # ISO date or datetime
    note: Optional[str] = None
