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


class RateCardCreate(BaseModel):
    partner_id: Optional[str] = None
    university_id: str
    university_name: str
    program_level: Literal[
        "bachelors",
        "masters",
        "diploma",
        "phd",
        "other",
    ]
    intake: Optional[str] = None
    rate_type: Literal["percentage", "flat_amount"]
    rate_value: float
    currency: str = "USD"
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None


class RateCardUpdate(BaseModel):
    rate_type: Optional[Literal["percentage", "flat_amount"]] = None
    rate_value: Optional[float] = None
    currency: Optional[str] = None
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
