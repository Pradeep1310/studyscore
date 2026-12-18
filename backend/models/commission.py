"""Request/response models for the Commission Case Platform."""
from typing import Literal, Optional
from pydantic import BaseModel, Field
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
# commission_base: what the fee_base number represents / is evidenced
# against. Only capped_amount has any computational effect (it activates
# base_cap_amount in _compute_expected_commission, routes/commission.py);
# the other five values are purely declarative -- they change nothing in
# the arithmetic, only what a counsellor is told to enter as fee_base and
# what a base dispute is evidenced against later.
CommissionBase = Literal[
    "first_year_tuition",
    "full_program_tuition",
    "net_tuition_after_scholarship",
    "gross_tuition_before_scholarship",
    "per_semester_tuition",
    "capped_amount",
]
# tax_treatment: zero_rated_export, gst_10_au, gst_18_in and none all have
# a rate fixed by definition (restating an already-selected, already
# verified regime); vat has no universal rate (roughly 5-27% by country),
# so it alone requires tax_rate_override -- see
# routes/commission.py's _validate_tax_rate_override. Tax guardrail, load
# bearing: this system records and categorizes tax amounts, it never
# computes or asserts a tax position. Every tax specific must be verified
# with a CA before it affects a real claim.
TaxTreatment = Literal[
    "zero_rated_export",
    "gst_10_au",
    "gst_18_in",
    "vat",
    "none",
]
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
    rate_value: float = Field(gt=0)
    currency: str = "USD"
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    # commission_base and tax_treatment are REQUIRED, no default: both are
    # an explicit per-card choice the agency must make (see item 15), never
    # a silent guess. base_cap_amount/commission_cap_amount/
    # tax_rate_override are conditionally required -- enforced in
    # routes/commission.py's _validate_base_cap / _validate_tax_rate_override,
    # not here, because the condition is cross-field.
    commission_base: CommissionBase
    base_cap_amount: Optional[float] = Field(default=None, gt=0)
    commission_cap_amount: Optional[float] = Field(default=None, gt=0)
    tax_treatment: TaxTreatment
    tax_rate_override: Optional[float] = None
class RateCardUpdate(BaseModel):
    rate_type: Optional[Literal["percentage", "flat_amount"]] = None
    rate_value: Optional[float] = None
    currency: Optional[str] = None
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    # All five Optional with no default so routes/commission.py's
    # exclude_unset=True can tell "field omitted" (leave as-is) apart from
    # "field explicitly set to null" (clear it) -- needed to, e.g., clear
    # base_cap_amount when moving commission_base away from capped_amount.
    commission_base: Optional[CommissionBase] = None
    base_cap_amount: Optional[float] = None
    commission_cap_amount: Optional[float] = None
    tax_treatment: Optional[TaxTreatment] = None
    tax_rate_override: Optional[float] = None
class FeeBase(BaseModel):
    amount: float = Field(gt=0)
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
