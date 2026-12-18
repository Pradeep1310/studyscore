"""Request/response models for the Commission Claims + Remittances ledger.This is the reconciliation layer sitting on top of commission_cases: a caseproduces claims (money the agency is owed), and remittances (real bankreceipts) get allocated against claims to reconcile them.Phase-2 hooks (parent_claim_id, split_pct, split_base, negative amounts) areschema-only in this build -- no split/clawback ENGINE exists yet. Only aminimal, manual, owner/manager-gated clawback claim path ships now, justenough for an offset_against_clawback remittance line to have something toreference. See routes/commission_claims.py's module docstring for the fullscope boundary (what's built now vs Phase 2 vs never).Installment-specific fields (installment_number, installment_total,trigger_condition, trigger_met_at) and rate-card tax/commission-base fieldsare declared here already since the claim schema needs them, but the actual"raise an installment claim" endpoint and rate card field wiring are thenext two items in the agreed build order, not this one."""

from typing import Literal, Optional, List

from pydantic import BaseModel, Field


DeductionCategory = Literal[
    "withholding_tax",
    "bank_charges",
    "fx_variance",
    "aggregator_service_fee",
    "offset_against_clawback",
    "tax_gst_vat",
    "unexplained",
]

ClaimType = Literal["standard", "installment", "bonus", "adjustment", "clawback"]

# pending_trigger: installment not yet claimable (Phase: installments).
# raised/overdue/persistent_non_payment: the aging-active ladder.
# disputed: open, but aging PAUSED (a dispute is engagement, not silence).
# reconciled/reconciled_with_deductions/written_off/voided: terminal.
ClaimStatus = Literal[
    "pending_trigger",
    "raised",
    "overdue",
    "persistent_non_payment",
    "disputed",
    "reconciled",
    "reconciled_with_deductions",
    "written_off",
    "voided",
]

TERMINAL_CLAIM_STATUSES = ("reconciled", "reconciled_with_deductions", "written_off", "voided")
AGING_ACTIVE_STATUSES = ("raised", "overdue", "persistent_non_payment")

TriggerCondition = Literal["census_p1", "census_p2", "on_enrolment", "on_completion"]

DelayReason = Literal[
    "awaiting_po",
    "vendor_registration",
    "portal_submission",
    "tax_docs_pending",
    "under_review",
    "no_response",
]

LineType = Literal["commission", "bonus", "adjustment", "offset_against_clawback", "credit_note"]
RemittanceStatus = Literal["unallocated", "partially_allocated", "fully_allocated"]
CaseProgressStage = Literal["offer", "enrolled", "census_passed", "census_passed_2", "completed"]


class CaseProgressRequest(BaseModel):
    stage: CaseProgressStage
    date: Optional[str] = None  # real milestone date; defaults to now if omitted


class RaiseClaimRequest(BaseModel):
    note: Optional[str] = None


class RaiseInstallmentPlanRequest(BaseModel):
    """Raises installment 1 AND creates the plan in one call -- there is no
    separate plan-creation endpoint. installments 2..N are created
    immediately in pending_trigger with claimed_amount null; the plan is
    immutable afterward (a wrong plan is voided, never edited).
    """

    claimed_amount: float = Field(gt=0)  # installment 1's own amount, manually entered
    trigger_condition: TriggerCondition  # installment 1's OWN trigger (e.g. census_p1)
    installment_total: int  # total plan size, must be >= 2
    subsequent_trigger_conditions: List[TriggerCondition]  # for installments 2..N, len == installment_total - 1
    note: Optional[str] = None


class RaiseNextInstallmentRequest(BaseModel):
    """Raises installment 2..N once its trigger_met_at is stamped. The
    amount is always manually entered here too -- never auto-computed from
    a fixed split -- and re-validated against current headroom.
    """

    claimed_amount: float = Field(gt=0)
    note: Optional[str] = None


class RaiseClawbackClaimRequest(BaseModel):
    claimed_amount: float = Field(gt=0)  # sign-normalized to negative server-side regardless of input sign
    note: str


class WriteOffRequest(BaseModel):
    reason: str


class VoidRequest(BaseModel):
    reason: str


class SetDelayReasonRequest(BaseModel):
    delay_reason: DelayReason
    note: str


class DeductionInput(BaseModel):
    category: DeductionCategory
    amount: float = Field(gt=0)
    reference: Optional[str] = None
    note: Optional[str] = None


class RemittanceCreate(BaseModel):
    partner_id: str
    remittance_reference: Optional[str] = None
    received_amount: float = Field(gt=0)
    received_currency: str
    received_date: Optional[str] = None
    firc_reference: Optional[str] = None
    purpose_code: Optional[str] = None
    fx_rate_applied: Optional[float] = Field(default=None, gt=0)
    fx_rate_source: Optional[str] = None
    statement_file_ref: Optional[str] = None


class RemittanceLineCreate(BaseModel):
    claim_id: str
    line_type: LineType
    gross_amount: float  # sign rules per line_type enforced in route
    deductions: List[DeductionInput] = []


class RemittanceLinesBatchCreate(BaseModel):
    """A net settlement ("we owe you 10,000, you owe us 2,000, we send
    8,000") needs its positive and negative lines validated TOGETHER --
    checking the received_amount cap against a single positive line before
    its compensating negative line is known would wrongly reject it. All
    lines belonging to one settlement are submitted and validated as one
    batch, not one call per line.
    """

    lines: List[RemittanceLineCreate]


class SingleClaimPaymentRequest(BaseModel):
    """Thin convenience wrapper: creates a one-line remittance under the
    hood, so both this and the full remittance path write to one model.
    """

    gross_amount: float = Field(gt=0)
    received_currency: str
    received_date: Optional[str] = None
    deductions: List[DeductionInput] = []
    remittance_reference: Optional[str] = None
