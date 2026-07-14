"""Request/response models for the Commission Case Platform."""

from typing import Literal, Optional

from pydantic import BaseModel, Field


PartnerType = Literal[
    "aggregator",
    "master_agent",
    "pathway",
    "institution_direct",
]

PartnerStatus = Literal["active", "inactive"]


class ContactCreate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None


class PaymentTermsCreate(BaseModel):
    net_days: int = 60
    anchor: Literal[
        "claim_raised",
        "census_date",
        "enrollment_date",
    ] = "claim_raised"


class PartnerCreate(BaseModel):
    name: str
    type: PartnerType
    university_ref: Optional[str] = None
    contacts: list[ContactCreate] = Field(default_factory=list)
    default_payment_terms: PaymentTermsCreate = Field(
        default_factory=PaymentTermsCreate
    )
    status: PartnerStatus = "active"


class PartnerUpdate(BaseModel):
    name: Optional[str] = None
    type: Optional[PartnerType] = None
    university_ref: Optional[str] = None
    contacts: Optional[list[ContactCreate]] = None
    default_payment_terms: Optional[PaymentTermsCreate] = None
    status: Optional[PartnerStatus] = None


class PartnerRiskFlagRequest(BaseModel):
    flagged: bool
    reason: Optional[str] = None
