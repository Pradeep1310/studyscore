"""Commission Claims + Remittances: the reconciliation ledger.Scope boundary (explicit, per the research pass this build responds to):  BUILT NOW: case lifecycle progression (applied -> offer -> enrolled ->  census_passed -> census_passed_2 -> completed) with real milestone dates;  standard claim raising; a minimal manual clawback claim (owner/manager  only, note required, no automated lifecycle -- just enough for an  offset_against_clawback remittance line to have a target); the  remittances collection with categorized-deduction reconciliation (R1);  write-off/void; delay-reason-gated aging/escalation; installment claims  (claim_type=installment, plan created on installment 1's raise,  installments 2..N gated on trigger_met_at, never auto-raised).  NEXT (not in this delivery): rate card commission_base/tax_treatment/  base_cap_amount fields.  PHASE 2 (schema hooks only, no engine): parent_claim_id/split_pct/  split_base for master/sub-agent splits; automated clawback resolution;  statement CSV/PDF import; bonus auto-reconciliation.  NEVER: money movement/advances (this is a ledger, not a lender); partner  API integrations (none exist, everything here is manual entry).Tax guardrail, load-bearing, repeated wherever tax fields appear: thissystem records and categorizes tax amounts. It never computes or asserts atax position. Every tax specific must be verified with a CA before itaffects a real claim."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import get_current_user, require_roles
from core.tenancy import now_iso, log_activity
from core.money import D, money
from core.pagination import paginate, page_params
from models.commission_claims import (
    CaseProgressRequest,
    RaiseClaimRequest,
    RaiseInstallmentPlanRequest,
    RaiseNextInstallmentRequest,
    RaiseClawbackClaimRequest,
    WriteOffRequest,
    VoidRequest,
    SetDelayReasonRequest,
    RemittanceCreate,
    RemittanceLineCreate,
    RemittanceLinesBatchCreate,
    SingleClaimPaymentRequest,
    TERMINAL_CLAIM_STATUSES,
    AGING_ACTIVE_STATUSES,
)

router = APIRouter(tags=["commission-claims"])

# ---------------------------------------------------------------------------
# Named constants -- all in one place, per the explicit instruction that
# these must be trivially reconfigurable later without a schema change.
# ---------------------------------------------------------------------------
# R1 tolerance: floor and cap are absolute (in the claim's own currency),
# percentage is of claimed_amount. The cap is deliberate and non-negotiable:
# without it, a large claim would silently absorb real money as "tolerance",
# which is exactly the leakage this ledger exists to catch.
TOLERANCE_FLOOR = 1.0
TOLERANCE_PERCENTAGE = 0.005
TOLERANCE_CAP = 25.0

# Escalation ladder, measured in days past due_date.
AGING_OVERDUE_DAYS = 0
AGING_REMINDER_1_DAYS = 7
AGING_REMINDER_2_DAYS = 21
AGING_PERSISTENT_NONPAYMENT_DAYS = 45

# A benign delay_reason older than this surfaces in the stale-review list.
# No auto-resume -- visibility only.
STALE_DELAY_REASON_DAYS = 30

# Case lifecycle stage ordering + which stage writes which real-world date.
STAGE_ORDER = ["applied", "offer", "enrolled", "census_passed", "census_passed_2", "completed"]
STAGE_DATE_FIELD = {
    "enrolled": "enrollment_date",
    "census_passed": "census_date",
    "census_passed_2": "census_date_2",
    "completed": "completion_date",
}

# Which installment trigger_condition is satisfied by which stage (used by
# the installment build, wired here already since progression must stamp
# trigger_met_at the moment it's reached -- it does NOT auto-raise the
# claim; claims are never auto-generated).
TRIGGER_TO_STAGE = {
    "census_p1": "census_passed",
    "census_p2": "census_passed_2",
    "on_enrolment": "enrolled",
    "on_completion": "completed",
}

# Composed from the two maps above (never duplicated): which real-world
# case date field satisfies a given installment's trigger_condition. Used
# for installment aging anchors specifically -- NOT the rate card's
# contracted_payment_terms.anchor lookup used by standard claims, since a
# case only has one census_date but installments can be gated on
# DIFFERENT census points (census_p1 vs census_p2). Anchoring installment 2
# to census_date (installment 1's date) instead of census_date_2 would
# make it born overdue.
TRIGGER_TO_DATE_FIELD = {
    trig: STAGE_DATE_FIELD[stage]
    for trig, stage in TRIGGER_TO_STAGE.items()
}

# ---------------------------------------------------------------------------
# Date helpers -- tolerant of both naive and timezone-aware ISO strings,
# since a counsellor-supplied milestone date may omit a timezone while
# now_iso() always includes one.
# ---------------------------------------------------------------------------
def _parse_iso(s: str) -> datetime:
    dt = datetime.fromisoformat(s)

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    return dt


def _add_days(iso_str: str, days: float) -> str:
    return (_parse_iso(iso_str) + timedelta(days=days)).isoformat()


def _days_between(earlier_iso: str, later_iso: str) -> float:
    return (_parse_iso(later_iso) - _parse_iso(earlier_iso)).total_seconds() / 86400.0


def _tolerance(amount: float) -> float:
    return min(max(TOLERANCE_FLOOR, TOLERANCE_PERCENTAGE * abs(amount)), TOLERANCE_CAP)


# ---------------------------------------------------------------------------
# Case lifecycle progression
# ---------------------------------------------------------------------------
@router.post("/commission/cases/{case_id}/progress")
async def progress_case(
    case_id: str,
    payload: CaseProgressRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    case = await db.commission_cases.find_one(
        {"id": case_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not case:
        raise HTTPException(404, "Case not found")

    current_stage = case.get("student_journey_stage", "applied")
    current_idx = STAGE_ORDER.index(current_stage) if current_stage in STAGE_ORDER else 0
    new_idx = STAGE_ORDER.index(payload.stage)

    if new_idx <= current_idx:
        raise HTTPException(
            400,
            f"Cannot move backward or repeat: case is already at '{current_stage}'",
        )

    now = now_iso()
    milestone_date = payload.date or now
    set_fields = {"student_journey_stage": payload.stage, "updated_at": now}
    date_field = STAGE_DATE_FIELD.get(payload.stage)

    if date_field:
        set_fields[date_field] = milestone_date

    await db.commission_cases.update_one(
        {"id": case_id, "tenant_id": user["tenant_id"]},
        {"$set": set_fields},
    )

    # Stamp trigger_met_at on any pending_trigger installment claims whose
    # trigger_condition this stage satisfies. Does NOT auto-raise them.
    matching_trigger = next(
        (trig for trig, stage in TRIGGER_TO_STAGE.items() if stage == payload.stage),
        None,
    )

    if matching_trigger:
        await db.commission_claims.update_many(
            {
                "case_id": case_id,
                "tenant_id": user["tenant_id"],
                "status": "pending_trigger",
                "trigger_condition": matching_trigger,
            },
            {"$set": {"trigger_met_at": now}},
        )

    return await db.commission_cases.find_one(
        {"id": case_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )


# ---------------------------------------------------------------------------
# Claim raising
# ---------------------------------------------------------------------------
def _resolve_anchor_date(case: dict, anchor_type: str, claim_raised_at: str) -> str:
    """Never silently falls back -- an anchor pointing at a milestone the    case hasn't actually reached yet is a data problem, not a default to    paper over.    """
    if anchor_type == "census_date":
        d = case.get("census_date")

        if not d:
            raise HTTPException(
                400,
                "Rate card anchor is census_date but this case has no recorded census_date; progress the case first.",
            )

        return d

    if anchor_type == "enrollment_date":
        d = case.get("enrollment_date")

        if not d:
            raise HTTPException(
                400,
                "Rate card anchor is enrollment_date but this case has no recorded enrollment_date; progress the case first.",
            )

        return d

    return claim_raised_at  # "claim_raised"


def _resolve_installment_anchor_date(case: dict, trigger_condition: str) -> str:
    """Every installment (1 through N) anchors to ITS OWN trigger's real    case date, never the rate card's generic anchor lookup. Never falls    back silently -- if the case hasn't recorded that date yet, raising    fails with a clear 400, the same principle as _resolve_anchor_date.    """
    date_field = TRIGGER_TO_DATE_FIELD[trigger_condition]
    d = case.get(date_field)

    if not d:
        raise HTTPException(
            400,
            f"Cannot raise: case has no recorded {date_field} yet "
            f"(required by trigger_condition={trigger_condition}); progress the case first.",
        )

    return d


def _empty_claim_shell(case: dict, claim_type: str, user: dict) -> dict:
    """Fields common to every claim type, defaulted to None/empty. Callers    fill in the fields specific to their claim_type on top of this.    """
    now = now_iso()

    return {
        "id": str(uuid.uuid4()),
        "tenant_id": user["tenant_id"],
        "case_id": case["id"],
        "payer_partner_id": case["payer_partner_id"],
        "claim_type": claim_type,
        "status": "raised",
        "claimed_amount": None,
        "rate_card_id": case.get("rate_card_id"),
        "installment_number": None,
        "installment_total": None,
        "trigger_condition": None,
        "trigger_met_at": None,
        "claim_currency": None,
        "contract_currency": None,
        "receipt_currency": None,
        "fx_rate_applied": None,
        "fx_rate_source": None,
        "tax_treatment": None,
        "tax_amount": None,
        "anchor_type": None,
        "anchor_date": None,
        "net_days": None,
        "due_date": None,
        "reminder_1_generated_at": None,
        "reminder_2_generated_at": None,
        "delay_reason": None,
        "delay_reason_set_at": None,
        "delay_reason_note": None,
        "tolerance_absorbed": None,
        "dispute_reason": None,
        "written_off_reason": None,
        "voided_reason": None,
        "tax_invoice_number": None,
        "po_number": None,
        "parent_claim_id": None,
        "split_pct": None,
        "split_base": None,
        "note": None,
        "raised_at": now,
        "created_at": now,
        "updated_at": now,
        "created_by": user["id"],
    }


@router.post("/commission/cases/{case_id}/claims")
async def raise_claim(
    case_id: str,
    payload: RaiseClaimRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    case = await db.commission_cases.find_one(
        {"id": case_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not case:
        raise HTTPException(404, "Case not found")

    # An auto-generated claim on a case with no reliable amount would poison
    # the ledger; refuse rather than claim a wrong figure. These guardrails
    # apply to every installment raise too, not just this standard path.
    if case.get("rate_missing"):
        raise HTTPException(
            400,
            "Cannot raise a claim: no rate card resolved for this case (rate_missing=True)",
        )

    if not case.get("fee_base"):
        raise HTTPException(400, "Cannot raise a claim: case has no fee_base")

    if not case.get("expected_commission"):
        raise HTTPException(
            400,
            "Cannot raise a claim: no expected_commission computed for this case",
        )

    existing_active = await db.commission_claims.find_one(
        {
            "case_id": case_id,
            "tenant_id": user["tenant_id"],
            "claim_type": "standard",
            "status": {"$nin": list(TERMINAL_CLAIM_STATUSES)},
        },
        {"_id": 0, "id": 1},
    )

    if existing_active:
        raise HTTPException(
            409,
            "This case already has an active standard claim; it must close before another can be raised",
        )

    # Standard and installment are mutually exclusive on a case (I2).
    existing_installment_plan = await db.commission_claims.find_one(
        {
            "case_id": case_id,
            "tenant_id": user["tenant_id"],
            "claim_type": "installment",
            "status": {"$ne": "voided"},
        },
        {"_id": 0, "id": 1},
    )

    if existing_installment_plan:
        raise HTTPException(
            409,
            "This case has an installment plan; standard and installment claims are mutually exclusive on the same case",
        )

    now = now_iso()
    claimed = case["expected_commission"]
    terms = claimed.get("contracted_payment_terms") or {
        "net_days": 60,
        "anchor": "claim_raised",
    }
    anchor_type = terms.get("anchor", "claim_raised")
    anchor_date = _resolve_anchor_date(case, anchor_type, claim_raised_at=now)
    net_days = terms.get("net_days", 60)
    due_date = _add_days(anchor_date, net_days)
    rate_card = None

    if case.get("rate_card_id"):
        rate_card = await db.rate_cards.find_one(
            {"id": case["rate_card_id"], "tenant_id": user["tenant_id"]},
            {"_id": 0},
        )

    doc = _empty_claim_shell(case, "standard", user)
    doc.update(
        {
            "claimed_amount": {
                "amount": claimed["amount"],
                "currency": claimed["currency"],
            },
            "claim_currency": claimed["currency"],
            "contract_currency": (rate_card or {}).get("currency", claimed["currency"]),
            "anchor_type": anchor_type,
            "anchor_date": anchor_date,
            "net_days": net_days,
            "due_date": due_date,
            "note": payload.note,
        }
    )

    await db.commission_claims.insert_one(doc)
    doc.pop("_id", None)

    return doc


@router.post("/commission/cases/{case_id}/clawback-claims")
async def raise_clawback_claim(
    case_id: str,
    payload: RaiseClawbackClaimRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    """Minimal manual path (owner/manager only, note required). No    automated clawback lifecycle -- this exists only so an    offset_against_clawback remittance line has a claim to reference. The    real clawback resolution engine is Phase 2.    """
    case = await db.commission_cases.find_one(
        {"id": case_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not case:
        raise HTTPException(404, "Case not found")

    now = now_iso()
    currency = (
        (case.get("expected_commission") or {}).get("currency")
        or (case.get("fee_base") or {}).get("currency")
        or "USD"
    )
    amount = money(-abs(D(payload.claimed_amount)))
    doc = _empty_claim_shell(case, "clawback", user)
    doc.update(
        {
            "claimed_amount": {"amount": amount, "currency": currency},
            "claim_currency": currency,
            "contract_currency": currency,
            "anchor_type": "claim_raised",
            "anchor_date": now,
            "net_days": 0,
            "due_date": now,
            "note": payload.note,
        }
    )

    await db.commission_claims.insert_one(doc)
    doc.pop("_id", None)

    return doc


@router.post("/commission/cases/{case_id}/installment-claims")
async def raise_installment_plan(
    case_id: str,
    payload: RaiseInstallmentPlanRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    """Raises installment 1 AND creates the whole plan in one call (I1) --    installments 2..N are created immediately in pending_trigger with    claimed_amount null, full plan visible upfront. The plan is immutable    afterward: a wrong plan is voided (I4), never edited -- no plan-edit    endpoint exists on purpose.    """
    case = await db.commission_cases.find_one(
        {"id": case_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not case:
        raise HTTPException(404, "Case not found")

    # Same guardrails as a standard claim -- an unreliable amount must
    # never be claimed, installment or not.
    if case.get("rate_missing"):
        raise HTTPException(
            400,
            "Cannot raise a claim: no rate card resolved for this case (rate_missing=True)",
        )

    if not case.get("fee_base"):
        raise HTTPException(400, "Cannot raise a claim: case has no fee_base")

    if not case.get("expected_commission"):
        raise HTTPException(
            400,
            "Cannot raise a claim: no expected_commission computed for this case",
        )

    if payload.installment_total < 2:
        raise HTTPException(
            400,
            "installment_total must be at least 2; use the standard claim endpoint for a single-payment case",
        )

    if len(payload.subsequent_trigger_conditions) != payload.installment_total - 1:
        raise HTTPException(
            400,
            f"subsequent_trigger_conditions must have exactly {payload.installment_total - 1} "
            f"entries for installment_total={payload.installment_total}",
        )

    # Standard and installment are mutually exclusive on a case (I2).
    existing_standard = await db.commission_claims.find_one(
        {
            "case_id": case_id,
            "tenant_id": user["tenant_id"],
            "claim_type": "standard",
            "status": {"$nin": list(TERMINAL_CLAIM_STATUSES)},
        },
        {"_id": 0, "id": 1},
    )

    if existing_standard:
        raise HTTPException(
            409,
            "This case has an active standard claim; standard and installment claims are mutually exclusive on the same case",
        )

    existing_plan = await db.commission_claims.find_one(
        {
            "case_id": case_id,
            "tenant_id": user["tenant_id"],
            "claim_type": "installment",
            "status": {"$ne": "voided"},
        },
        {"_id": 0, "id": 1},
    )

    if existing_plan:
        raise HTTPException(409, "This case already has an installment plan")

    ceiling = case["expected_commission"]["amount"]

    if payload.claimed_amount > ceiling:
        raise HTTPException(
            400,
            f"Claimed amount {payload.claimed_amount} exceeds the case's expected_commission ceiling {ceiling}",
        )

    now = now_iso()
    currency = case["expected_commission"]["currency"]
    terms = case["expected_commission"].get("contracted_payment_terms") or {"net_days": 60}
    net_days = terms.get("net_days", 60)
    anchor_date = _resolve_installment_anchor_date(case, payload.trigger_condition)
    due_date = _add_days(anchor_date, net_days)
    installment_1 = _empty_claim_shell(case, "installment", user)
    installment_1.update(
        {
            "claimed_amount": {"amount": payload.claimed_amount, "currency": currency},
            "claim_currency": currency,
            "contract_currency": currency,
            "installment_number": 1,
            "installment_total": payload.installment_total,
            "trigger_condition": payload.trigger_condition,
            "trigger_met_at": anchor_date,  # its own trigger is, by definition, already met -- that date is what we just resolved it against
            "anchor_type": payload.trigger_condition,
            "anchor_date": anchor_date,
            "net_days": net_days,
            "due_date": due_date,
            "note": payload.note,
        }
    )

    await db.commission_claims.insert_one(installment_1)
    installment_1.pop("_id", None)
    plan = [installment_1]

    for i, trig in enumerate(payload.subsequent_trigger_conditions, start=2):
        pending = _empty_claim_shell(case, "installment", user)
        pending.update(
            {
                "status": "pending_trigger",
                "claimed_amount": None,
                "claim_currency": currency,
                "contract_currency": currency,
                "installment_number": i,
                "installment_total": payload.installment_total,
                "trigger_condition": trig,
            }
        )
        await db.commission_claims.insert_one(pending)
        pending.pop("_id", None)
        plan.append(pending)

    return {"plan": plan}


@router.post("/commission/claims/{claim_id}/raise-installment")
async def raise_next_installment(
    claim_id: str,
    payload: RaiseNextInstallmentRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    """Raises installment 2..N. Never auto-raised: satisfying the trigger    only stamps trigger_met_at and surfaces the prompt (see progress_case    and the aging backstop below) -- this endpoint is the counsellor's    explicit action, and it re-resolves both the amount ceiling and the    aging anchor fresh, never trusting stale values from plan-creation time.    """
    q = {"id": claim_id, "tenant_id": user["tenant_id"]}
    claim = await db.commission_claims.find_one(q, {"_id": 0})

    if not claim:
        raise HTTPException(404, "Claim not found")

    if claim["claim_type"] != "installment":
        raise HTTPException(400, "This endpoint only raises installment claims")

    if claim["status"] != "pending_trigger":
        raise HTTPException(
            409,
            f"Claim is not pending_trigger (current status: {claim['status']})",
        )

    if not claim.get("trigger_met_at"):
        raise HTTPException(400, "Cannot raise: trigger_condition has not been met yet")

    case = await db.commission_cases.find_one(
        {"id": claim["case_id"], "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not case:
        raise HTTPException(404, "Case not found")

    if not case.get("expected_commission"):
        raise HTTPException(400, "Cannot raise: case has no expected_commission")

    # Headroom (I3): the ceiling as it stands NOW (disruption events may
    # have moved it since the plan was created), minus every non-voided
    # installment claim's claimed_amount on this case (this claim excluded,
    # since it has none yet). Never silently clamp -- a breach is a 400.
    ceiling = case["expected_commission"]["amount"]
    other_installments = await db.commission_claims.find(
        {
            "case_id": claim["case_id"],
            "tenant_id": user["tenant_id"],
            "claim_type": "installment",
            "status": {"$ne": "voided"},
            "id": {"$ne": claim_id},
        },
        {"_id": 0, "claimed_amount": 1},
    ).to_list(100)
    already_claimed = money(sum((D((c["claimed_amount"] or {}).get("amount", 0)) for c in other_installments), D(0)))
    headroom = money(D(ceiling) - D(already_claimed))

    if payload.claimed_amount > headroom:
        raise HTTPException(
            400,
            f"Claimed amount {payload.claimed_amount} exceeds remaining headroom {headroom} "
            f"(ceiling {ceiling} minus already-claimed {already_claimed})",
        )

    now = now_iso()
    currency = case["expected_commission"]["currency"]
    terms = case["expected_commission"].get("contracted_payment_terms") or {"net_days": 60}
    net_days = terms.get("net_days", 60)
    anchor_date = _resolve_installment_anchor_date(case, claim["trigger_condition"])
    due_date = _add_days(anchor_date, net_days)

    await db.commission_claims.update_one(
        q,
        {
            "$set": {
                "status": "raised",
                "claimed_amount": {
                    "amount": payload.claimed_amount,
                    "currency": currency,
                },
                "anchor_type": claim["trigger_condition"],
                "anchor_date": anchor_date,
                "net_days": net_days,
                "due_date": due_date,
                "raised_at": now,
                "note": payload.note,
                "updated_at": now,
            }
        },
    )

    return await db.commission_claims.find_one(q, {"_id": 0})


@router.post("/commission/claims/{claim_id}/write-off")
async def write_off_claim(
    claim_id: str,
    payload: WriteOffRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": claim_id, "tenant_id": user["tenant_id"]}
    claim = await db.commission_claims.find_one(q, {"_id": 0})

    if not claim:
        raise HTTPException(404, "Claim not found")

    if claim["status"] in TERMINAL_CLAIM_STATUSES:
        raise HTTPException(409, "Claim is already closed")

    now = now_iso()
    await db.commission_claims.update_one(
        q,
        {
            "$set": {
                "status": "written_off",
                "written_off_reason": payload.reason,
                "updated_at": now,
            }
        },
    )

    return await db.commission_claims.find_one(q, {"_id": 0})


@router.post("/commission/claims/{claim_id}/void")
async def void_claim(
    claim_id: str,
    payload: VoidRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": claim_id, "tenant_id": user["tenant_id"]}
    claim = await db.commission_claims.find_one(q, {"_id": 0})

    if not claim:
        raise HTTPException(404, "Claim not found")

    if claim["status"] in TERMINAL_CLAIM_STATUSES:
        raise HTTPException(409, "Claim is already closed")

    now = now_iso()
    await db.commission_claims.update_one(
        q,
        {
            "$set": {
                "status": "voided",
                "voided_reason": payload.reason,
                "updated_at": now,
            }
        },
    )

    return await db.commission_claims.find_one(q, {"_id": 0})


# ---------------------------------------------------------------------------
# Delay reasons
# ---------------------------------------------------------------------------
@router.put("/commission/claims/{claim_id}/delay-reason")
async def set_delay_reason(
    claim_id: str,
    payload: SetDelayReasonRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": claim_id, "tenant_id": user["tenant_id"]}
    claim = await db.commission_claims.find_one(q, {"_id": 0})

    if not claim:
        raise HTTPException(404, "Claim not found")

    now = now_iso()
    await db.commission_claims.update_one(
        q,
        {
            "$set": {
                "delay_reason": payload.delay_reason,
                "delay_reason_set_at": now,
                "delay_reason_note": payload.note,
                "updated_at": now,
            }
        },
    )
    await log_activity(
        user["tenant_id"],
        user,
        "commission_claim.delay_reason_set",
        "commission_claim",
        target_id=claim_id,
        target_name=None,
        meta={"delay_reason": payload.delay_reason, "note": payload.note},
    )

    return await db.commission_claims.find_one(q, {"_id": 0})


@router.get("/commission/claims/stale-delay-reasons")
async def list_stale_delay_reasons(user: dict = Depends(require_roles("agency_owner", "manager"))):
    """Registered before the /{claim_id} routes below so FastAPI doesn't    swallow this literal path as a claim_id path parameter.    """
    now = now_iso()
    cutoff = _add_days(now, -STALE_DELAY_REASON_DAYS)
    q = {
        "tenant_id": user["tenant_id"],
        "delay_reason": {"$ne": None},
        "delay_reason_set_at": {"$lte": cutoff},
    }

    return await db.commission_claims.find(q, {"_id": 0}).to_list(500)


# ---------------------------------------------------------------------------
# Aging / escalation -- computed lazily at read time, not a scheduled sweep.
# No cron/worker infra is currently active in this app; this keeps the
# guard at $0 infra cost. Tradeoff, stated plainly: a claim nobody looks at
# won't have its reminder timestamps written until someone finally views
# it -- the due-date math is always correct regardless, only the
# "reminder generated" bookkeeping is deferred.
# ---------------------------------------------------------------------------
async def _trigger_partner_risk_flag(claim: dict, tenant_id: str) -> None:
    now = now_iso()
    await db.partners.update_one(
        {"id": claim["payer_partner_id"], "tenant_id": tenant_id},
        {
            "$set": {
                "risk_flag": {
                    "flagged": True,
                    "reason": f"Persistent non-payment on claim {claim['id']}",
                    "flagged_at": now,
                },
                "updated_at": now,
            }
        },
    )


def _recompute_aging(claim: dict, now: str) -> dict:
    """Pure function: given a claim and the current time, return the $set    fields needed to bring its aging state up to date, or {} if nothing    has changed. Never mutates claim in place.    """
    if claim["status"] not in AGING_ACTIVE_STATUSES:
        return {}

    if claim.get("delay_reason"):
        return {}  # full pause while a benign reason is set -- due-date math is unaffected, only consequences are suppressed

    due = claim["due_date"]
    days_over = _days_between(due, now)
    updates: dict = {}

    if days_over >= AGING_PERSISTENT_NONPAYMENT_DAYS:
        if claim["status"] != "persistent_non_payment":
            updates["status"] = "persistent_non_payment"

        if days_over >= AGING_REMINDER_1_DAYS and not claim.get("reminder_1_generated_at"):
            updates["reminder_1_generated_at"] = now

        if days_over >= AGING_REMINDER_2_DAYS and not claim.get("reminder_2_generated_at"):
            updates["reminder_2_generated_at"] = now

    elif days_over >= AGING_REMINDER_2_DAYS:
        if claim["status"] == "raised":
            updates["status"] = "overdue"

        if not claim.get("reminder_1_generated_at"):
            updates["reminder_1_generated_at"] = now

        if not claim.get("reminder_2_generated_at"):
            updates["reminder_2_generated_at"] = now

    elif days_over >= AGING_REMINDER_1_DAYS:
        if claim["status"] == "raised":
            updates["status"] = "overdue"

        if not claim.get("reminder_1_generated_at"):
            updates["reminder_1_generated_at"] = now

    elif days_over >= AGING_OVERDUE_DAYS:
        if claim["status"] == "raised":
            updates["status"] = "overdue"

    if updates:
        updates["updated_at"] = now

    return updates


async def _backstop_check_trigger(claim: dict, tenant_id: str) -> dict:
    """I5: trigger evaluation is primarily event-driven (progress_case    stamps trigger_met_at the moment the matching stage is written). This    is only the lazy backstop, same pattern as aging -- catches a    pending_trigger claim whose case already has the relevant date    recorded but trigger_met_at was never stamped for some reason. Never    raises the claim itself; only stamps the flag, exactly like the event-    driven path does.    """
    if claim["status"] != "pending_trigger" or claim.get("trigger_met_at"):
        return {}

    date_field = TRIGGER_TO_DATE_FIELD.get(claim.get("trigger_condition"))

    if not date_field:
        return {}

    case = await db.commission_cases.find_one(
        {"id": claim["case_id"], "tenant_id": tenant_id},
        {"_id": 0, date_field: 1},
    )

    if case and case.get(date_field):
        now = now_iso()
        return {"trigger_met_at": now, "updated_at": now}

    return {}


async def _get_and_age_claim(claim_id: str, tenant_id: str) -> Optional[dict]:
    claim = await db.commission_claims.find_one(
        {"id": claim_id, "tenant_id": tenant_id},
        {"_id": 0},
    )

    if not claim:
        return None

    updates = await _backstop_check_trigger(claim, tenant_id) or _recompute_aging(
        claim,
        now_iso(),
    )

    if updates:
        await db.commission_claims.update_one(
            {"id": claim_id, "tenant_id": tenant_id},
            {"$set": updates},
        )
        claim.update(updates)

        if updates.get("status") == "persistent_non_payment":
            await _trigger_partner_risk_flag(claim, tenant_id)

    return claim


@router.get("/commission/claims/{claim_id}")
async def get_claim(claim_id: str, user: dict = Depends(require_roles("agency_owner", "manager"))):
    claim = await _get_and_age_claim(claim_id, user["tenant_id"])

    if not claim:
        raise HTTPException(404, "Claim not found")

    return claim


@router.get("/commission/claims")
async def list_claims(
    case_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"tenant_id": user["tenant_id"]}

    if case_id:
        q["case_id"] = case_id

    if status:
        q["status"] = status

    page = await paginate(db.commission_claims, q, "created_at", -1, limit, offset)
    claims = page["items"] if isinstance(page, dict) else page
    now = now_iso()
    aged = []

    for c in claims:
        updates = await _backstop_check_trigger(
            c,
            user["tenant_id"],
        ) or _recompute_aging(c, now)

        if updates:
            await db.commission_claims.update_one(
                {"id": c["id"], "tenant_id": user["tenant_id"]},
                {"$set": updates},
            )
            c.update(updates)

            if updates.get("status") == "persistent_non_payment":
                await _trigger_partner_risk_flag(c, user["tenant_id"])

        aged.append(c)

    if isinstance(page, dict):
        page["items"] = aged
        return page
    return aged


# ---------------------------------------------------------------------------
# R1: categorized-deduction reconciliation
# ---------------------------------------------------------------------------
def _apply_reconciliation(claim: dict, gross_amount: float, deductions: list) -> dict:
    """R1 + cumulative partial payments (Sprint 2).
    Gross-vs-claimed is judged on CUMULATIVE gross across all remittance
    lines ever allocated to this claim, so a genuine part-payment stays
    open (payment_state=partial, outstanding tracked) instead of being
    disputed, and only the final tranche reconciles. Deductions explain
    gross-to-net; an unexplained deduction or cumulative gross beyond
    claimed+tolerance disputes. All math Decimal, stored 2dp numeric."""
    claimed = D(claim["claimed_amount"]["amount"])
    currency = claim["claimed_amount"]["currency"]
    tol = D(_tolerance(float(claimed)))
    sum_deductions = sum((D(d["amount"]) for d in deductions), D(0))
    net_amount = D(gross_amount) - sum_deductions
    cum_gross = D(claim.get("amount_received_gross") or 0) + D(gross_amount)
    cum_deductions = D(claim.get("amount_deducted") or 0) + sum_deductions
    cum_net = D(claim.get("amount_received_net") or 0) + net_amount
    has_unexplained = any(d["category"] == "unexplained" for d in deductions)
    residual = claimed - cum_gross
    now = now_iso()
    set_fields: dict = {
        "updated_at": now,
        "amount_received_gross": money(cum_gross),
        "amount_deducted": money(cum_deductions),
        "amount_received_net": money(cum_net),
        "outstanding_amount": money(max(residual, D(0))),
    }
    if cum_net > claimed + tol or residual < -tol:
        set_fields["status"] = "disputed"
        set_fields["payment_state"] = "disputed"
        set_fields["dispute_reason"] = "Overpayment: cumulative received exceeds claimed amount beyond tolerance."
    elif has_unexplained:
        set_fields["status"] = "disputed"
        set_fields["payment_state"] = "disputed"
        set_fields["dispute_reason"] = "An 'unexplained' deduction was logged against this claim."
    elif abs(residual) <= tol:
        set_fields["status"] = "reconciled_with_deductions" if cum_deductions > 0 else "reconciled"
        set_fields["payment_state"] = "paid"
        set_fields["outstanding_amount"] = 0.0
        set_fields["tolerance_absorbed"] = {"amount": money(residual), "currency": currency}
    else:
        # Genuine part-payment: claim stays open in its aging status.
        set_fields["payment_state"] = "partial"
        if claim.get("status") == "disputed":
            set_fields["status"] = "raised"
            set_fields["dispute_reason"] = None
    return set_fields


# ---------------------------------------------------------------------------
# Remittances
# ---------------------------------------------------------------------------
@router.post("/commission/remittances")
async def create_remittance(
    payload: RemittanceCreate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    partner = await db.partners.find_one(
        {"id": payload.partner_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not partner:
        raise HTTPException(404, "Partner not found")

    now = now_iso()
    doc = {
        "id": str(uuid.uuid4()),
        "tenant_id": user["tenant_id"],
        "partner_id": payload.partner_id,
        "remittance_reference": payload.remittance_reference,
        "received_amount": payload.received_amount,
        "received_currency": payload.received_currency,
        "received_date": payload.received_date or now,
        "firc_reference": payload.firc_reference,
        "purpose_code": payload.purpose_code,
        "fx_rate_applied": payload.fx_rate_applied,
        "fx_rate_source": payload.fx_rate_source,
        "statement_file_ref": payload.statement_file_ref,
        "status": "unallocated",
        "lines": [],
        "created_at": now,
        "updated_at": now,
        "created_by": user["id"],
    }

    await db.remittances.insert_one(doc)
    doc.pop("_id", None)

    return doc


@router.get("/commission/remittances/{remittance_id}")
async def get_remittance(
    remittance_id: str,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    r = await db.remittances.find_one(
        {"id": remittance_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not r:
        raise HTTPException(404, "Remittance not found")

    return r


@router.get("/commission/remittances")
async def list_remittances(
    partner_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"tenant_id": user["tenant_id"]}

    if partner_id:
        q["partner_id"] = partner_id

    if status:
        q["status"] = status

    return await paginate(db.remittances, q, "received_date", -1, limit, offset)


@router.post("/commission/remittances/{remittance_id}/lines")
async def add_remittance_line(
    remittance_id: str,
    payload: RemittanceLinesBatchCreate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    """Accepts one or more lines, validated and committed together. A net    settlement's positive and negative lines must be submitted in the same    call: checking the received_amount cap against a lone positive line    before its compensating negative line is known would wrongly reject it    (see design note on the batch model itself).    """
    remittance = await db.remittances.find_one(
        {"id": remittance_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not remittance:
        raise HTTPException(404, "Remittance not found")

    if not payload.lines:
        raise HTTPException(400, "At least one line is required")

    seen = set()
    for lp in payload.lines:
        key = (lp.claim_id, lp.line_type)
        if key in seen:
            raise HTTPException(400, f"Duplicate line in batch for claim {lp.claim_id} ({lp.line_type}); combine them into one line")
        seen.add(key)
        if lp.line_type in ("commission", "bonus", "adjustment") and lp.gross_amount <= 0:
            raise HTTPException(400, f"gross_amount must be positive for a {lp.line_type} line (claim {lp.claim_id})")
        if lp.line_type in ("offset_against_clawback", "credit_note") and lp.gross_amount >= 0:
            raise HTTPException(400, f"gross_amount must be negative for a {lp.line_type} line (claim {lp.claim_id})")

    now = now_iso()
    prepared = []  # (claim, line_dict, recon_updates)
    batch_net_total = 0.0

    for line_payload in payload.lines:
        claim = await db.commission_claims.find_one(
            {"id": line_payload.claim_id, "tenant_id": user["tenant_id"]},
            {"_id": 0},
        )

        if not claim:
            raise HTTPException(404, f"Claim not found: {line_payload.claim_id}")

        if claim["status"] in TERMINAL_CLAIM_STATUSES:
            raise HTTPException(
                409,
                f"Claim {line_payload.claim_id} is already closed; cannot allocate a payment line to it",
            )

        # Cross-partner allocation is an entry error, not a feature.
        if claim["payer_partner_id"] != remittance["partner_id"]:
            raise HTTPException(
                400,
                f"Claim {line_payload.claim_id}'s payer_partner_id does not match the remittance's partner_id",
            )

        sum_deductions = money(sum((D(d.amount) for d in line_payload.deductions), D(0)))
        net_amount = money(D(line_payload.gross_amount) - D(sum_deductions))

        if line_payload.line_type in ("commission", "bonus") and net_amount < 0:
            raise HTTPException(
                400,
                f"net_amount cannot be negative for a commission/bonus line (claim {line_payload.claim_id})",
            )

        line = {
            "id": str(uuid.uuid4()),
            "claim_id": line_payload.claim_id,
            "line_type": line_payload.line_type,
            "gross_amount": line_payload.gross_amount,
            "deductions": [d.model_dump() for d in line_payload.deductions],
            "net_amount": net_amount,
            "created_at": now,
        }
        recon_updates = _apply_reconciliation(
            claim,
            line_payload.gross_amount,
            [d.model_dump() for d in line_payload.deductions],
        )
        recon_updates["receipt_currency"] = remittance["received_currency"]

        if remittance.get("fx_rate_applied"):
            recon_updates["fx_rate_applied"] = remittance["fx_rate_applied"]
            recon_updates["fx_rate_source"] = remittance.get("fx_rate_source")

        prepared.append((line_payload.claim_id, line, recon_updates))
        batch_net_total = money(D(batch_net_total) + D(net_amount))

    # The cap is checked once, against the WHOLE batch's net contribution --
    # not per line -- so a positive line and its compensating negative line
    # in the same call are judged by their combined effect.
    already_allocated = money(sum((D(l["net_amount"]) for l in remittance["lines"]), D(0)))
    tol = _tolerance(remittance["received_amount"])

    if already_allocated + batch_net_total > remittance["received_amount"] + tol:
        raise HTTPException(
            400,
            "This batch would allocate more than the remittance's received_amount",
        )

    for claim_id, _line, recon_updates in prepared:
        await db.commission_claims.update_one(
            {"id": claim_id, "tenant_id": user["tenant_id"]},
            {"$set": recon_updates},
        )

    new_lines = [line for _cid, line, _r in prepared]
    new_allocated = money(D(already_allocated) + D(batch_net_total))
    new_status = (
        "fully_allocated"
        if abs(new_allocated - remittance["received_amount"]) <= tol
        else "partially_allocated"
    )

    await db.remittances.update_one(
        {"id": remittance_id, "tenant_id": user["tenant_id"]},
        {
            "$push": {"lines": {"$each": new_lines}},
            "$set": {"status": new_status, "updated_at": now},
        },
    )

    return await db.remittances.find_one(
        {"id": remittance_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )


@router.post("/commission/claims/{claim_id}/payment")
async def record_single_claim_payment(
    claim_id: str,
    payload: SingleClaimPaymentRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    """Thin convenience: creates a single-line remittance under the hood.    Both this and the full POST /commission/remittances + .../lines path    write to exactly one model -- there is no separate payment record type.    """
    claim = await db.commission_claims.find_one(
        {"id": claim_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not claim:
        raise HTTPException(404, "Claim not found")

    now = now_iso()
    net_amount = money(D(payload.gross_amount) - sum((D(d.amount) for d in payload.deductions), D(0)))
    remittance_doc = {
        "id": str(uuid.uuid4()),
        "tenant_id": user["tenant_id"],
        "partner_id": claim["payer_partner_id"],
        "remittance_reference": payload.remittance_reference,
        "received_amount": net_amount,
        "received_currency": payload.received_currency,
        "received_date": payload.received_date or now,
        "firc_reference": None,
        "purpose_code": None,
        "fx_rate_applied": None,
        "fx_rate_source": None,
        "statement_file_ref": None,
        "status": "unallocated",
        "lines": [],
        "created_at": now,
        "updated_at": now,
        "created_by": user["id"],
    }

    await db.remittances.insert_one(remittance_doc)
    remittance_doc.pop("_id", None)

    line_payload = RemittanceLinesBatchCreate(
        lines=[
            RemittanceLineCreate(
                claim_id=claim_id,
                line_type="commission",
                gross_amount=payload.gross_amount,
                deductions=payload.deductions,
            )
        ]
    )

    return await add_remittance_line(remittance_doc["id"], line_payload, user)
