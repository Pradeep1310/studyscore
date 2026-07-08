"""Outbound messaging request bodies."""
from pydantic import BaseModel


class SendWhatsAppRequest(BaseModel):
    message: str


class SendEmailRequest(BaseModel):
    subject: str
    body: str
