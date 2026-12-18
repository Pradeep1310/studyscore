"""Auth / OTP / phone-link request models."""
from typing import Literal
from pydantic import BaseModel, EmailStr


class SignupRequest(BaseModel):
    agency_name: str
    full_name: str
    email: EmailStr
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AuthResponse(BaseModel):
    token: str
    user: dict


class SendOTPRequest(BaseModel):
    phone: str
    channel: Literal["whatsapp", "sms"] = "whatsapp"


class VerifyOTPRequest(BaseModel):
    phone: str
    code: str


class LinkPhoneSendRequest(BaseModel):
    phone: str
    channel: Literal["whatsapp", "sms"] = "whatsapp"


class LinkPhoneConfirmRequest(BaseModel):
    phone: str
    code: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


class AcceptInviteRequest(BaseModel):
    token: str
    password: str
