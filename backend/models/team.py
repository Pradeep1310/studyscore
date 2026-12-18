"""Team management request models."""
from typing import Literal
from pydantic import BaseModel, EmailStr


class CreateUserRequest(BaseModel):
    full_name: str
    email: EmailStr
    password: str
    role: Literal["manager", "counsellor", "staff"]


class InviteUserRequest(BaseModel):
    full_name: str
    email: EmailStr
    role: Literal["manager", "counsellor", "staff"]
