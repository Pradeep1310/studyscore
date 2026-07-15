"""Request/response models for the Commission Case Platform."""

from typing import Literal, Optional

from pydantic import BaseModel


class ContactCreate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None


class PaymentTermsCreate(BaseModel):
    net_days: int = 60
    anchor: Literal["claim_raised", "census_date", "enrollment_date"] = "claim_raised"


class PartnerCreate(BaseModel):
    name: str
    type: Literal["aggregator", "master_agent", "pathway", "institution_direct"]
    university_ref: Optional[str] = None
    contacts: list[ContactCreate] = []
    default_payment_terms: PaymentTermsCreate = PaymentTermsCreate()
    status: Literal["active", "inactive"] = "active"


class PartnerUpdate(BaseModel):
    name: Optional[str] = None
    type: Optional[
        Literal["aggregator", "master_agent", "pathway", "institution_direct"]
    ] = None
    university_ref: Optional[str] = None
    contacts: Optional[list[ContactCreate]] = None
    default_payment_terms: Optional[PaymentTermsCreate] = None
    status: Optional[Literal["active", "inactive"]] = None


class PartnerRiskFlagRequest(BaseModel):
    flagged: bool
    reason: Optional[str] = None


class RateCardCreate(BaseModel):
    # partner_id is REQUIRED, not nullable. It used to allow None to mean
    # "direct" — that meaning is obsolete now that institution_direct
    # partner records exist for every direct relationship. Keeping it
    # nullable would let a partner-specific rate silently fall back to a
    # generic one with no partner attached, producing a confidently wrong
    # expected_commission instead of an honest rate_missing=True. The
    # intake dimension gets a None fallback because intake is a detail
    # inside one negotiation; partner_id does not, because the partner is
    # the counterparty itself and terms never transfer across
    # counterparties. Mandatory partner_id also simplifies CSV import: no
    # ambiguous blank-partner row to interpret.
    partner_id: str
    university_id: str
    university_name: str
    program_level: Literal["bachelors", "masters", "diploma", "phd", "other"]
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


class FeeBase(BaseModel):
    amount: float
    currency: str = "USD"


class CommissionCaseCreate(BaseModel):
    student_id: str
    university_id: str
    university_name: str
    program_type: str
    program_level: Literal["bachelors", "masters", "diploma", "phd", "other"]
    intake: str
    payer_partner_id: str
    claim_chain: Literal["direct", "master_agent", "aggregator", "pathway"]
    fee_base: Optional[FeeBase] = None


DisruptionEventType = Literal[
    "deferral",
    "visa_refused",
    "withdrawal_before_census",
    "scholarship_or_discount",
    "partial_fee_payment",
    "direct_leakage",
    "onshore_transfer",
    "change_of_agent",
    "student_chose_another_offer",
    "possible_duplicate_flagged",
]


class DisruptionEventRequest(BaseModel):
    event_type: DisruptionEventType
    note: Optional[str] = None
    new_intake: Optional[str] = None
    new_fee_base_amount: Optional[float] = None
    # Only used as a last-resort currency source for scholarship_or_discount /
    # partial_fee_payment when there is neither a prior fee_base nor a
    # resolved rate card to inherit a currency from. Money code must never
    # guess a currency, so this is required input in that narrow case, not a
    # default.
    new_fee_base_currency: Optional[str] = None
