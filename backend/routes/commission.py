"""Commission Case Platform: partners, rate cards, cases, claims.Partners (Section 1, this build): the payer entities that actually owe theagency money. Every commission case references exactly one payer_partner_id,even for direct university relationships (type=institution_direct), soaging, escalation, and risk flagging always attach to a single entity,never a bare university-name string."""

import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from core.db import db
from core.security import get_current_user, require_roles
from core.tenancy import now_iso
from core.money import D, money
from core.pagination import paginate
from models.commission import PartnerCreate, PartnerUpdate, PartnerRiskFlagRequest

router = APIRouter(tags=["commission"])

_WHITESPACE_RX = re.compile(r"\s+")


def _normalize_name(name: str) -> str:
    return _WHITESPACE_RX.sub(" ", (name or "").strip().lower())


@router.get("/commission/partners")
async def list_partners(
    type: Optional[str] = None,
    status: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"tenant_id": user["tenant_id"]}

    if type:
        q["type"] = type

    if status:
        q["status"] = status

    return await paginate(db.partners, q, "name", 1, limit, offset)


@router.post("/commission/partners")
async def create_partner(
    payload: PartnerCreate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    name_normalized = _normalize_name(payload.name)
    existing = await db.partners.find_one(
        {
            "tenant_id": user["tenant_id"],
            "name_normalized": name_normalized,
        }
    )

    if existing:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "duplicate_partner",
                "message": f"A partner named '{existing['name']}' already exists.",
                "existing": existing,
            },
        )

    doc = {
        "id": str(uuid.uuid4()),
        "tenant_id": user["tenant_id"],
        "name": payload.name.strip(),
        "name_normalized": name_normalized,
        "type": payload.type,
        "university_ref": (
            payload.university_ref
            if payload.type == "institution_direct"
            else None
        ),
        "contacts": [c.model_dump() for c in payload.contacts],
        "default_payment_terms": payload.default_payment_terms.model_dump(),
        "status": payload.status,
        "risk_flag": {"flagged": False, "reason": None, "flagged_at": None},
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "created_by": user["id"],
    }

    await db.partners.insert_one(doc)
    doc.pop("_id", None)

    return doc


@router.get("/commission/partners/{partner_id}")
async def get_partner(
    partner_id: str,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    p = await db.partners.find_one(
        {"id": partner_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not p:
        raise HTTPException(404, "Partner not found")

    return p


@router.put("/commission/partners/{partner_id}")
async def update_partner(
    partner_id: str,
    payload: PartnerUpdate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": partner_id, "tenant_id": user["tenant_id"]}
    existing = await db.partners.find_one(q, {"_id": 0})

    if not existing:
        raise HTTPException(404, "Partner not found")

    updates = {
        k: v
        for k, v in payload.model_dump(exclude_unset=True).items()
        if v is not None
    }

    if "name" in updates:
        new_normalized = _normalize_name(updates["name"])
        clash = await db.partners.find_one(
            {
                "tenant_id": user["tenant_id"],
                "name_normalized": new_normalized,
                "id": {"$ne": partner_id},
            }
        )

        if clash:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "duplicate_partner",
                    "message": f"A partner named '{clash['name']}' already exists.",
                },
            )

        updates["name"] = updates["name"].strip()
        updates["name_normalized"] = new_normalized

    if "contacts" in updates:
        updates["contacts"] = [
            c if isinstance(c, dict) else c.model_dump()
            for c in updates["contacts"]
        ]

    if "default_payment_terms" in updates:
        v = updates["default_payment_terms"]
        updates["default_payment_terms"] = v if isinstance(v, dict) else v.model_dump()

    updates["updated_at"] = now_iso()

    await db.partners.update_one(q, {"$set": updates})

    return await db.partners.find_one(q, {"_id": 0})


@router.put("/commission/partners/{partner_id}/risk-flag")
async def set_partner_risk_flag(
    partner_id: str,
    payload: PartnerRiskFlagRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": partner_id, "tenant_id": user["tenant_id"]}
    existing = await db.partners.find_one(q, {"_id": 0})

    if not existing:
        raise HTTPException(404, "Partner not found")

    await db.partners.update_one(
        q,
        {
            "$set": {
                "risk_flag": {
                    "flagged": payload.flagged,
                    "reason": payload.reason,
                    "flagged_at": now_iso() if payload.flagged else None,
                },
                "updated_at": now_iso(),
            }
        },
    )

    return await db.partners.find_one(q, {"_id": 0})


from models.commission import RateCardCreate, RateCardUpdate  # noqa: E402

# Highest real-world VAT rate is Hungary at 27%; this validates the SHAPE
# of the number (catches a 185-for-18.5 typo before it ever reaches tax
# math), not a legal ceiling on what any jurisdiction could theoretically
# charge.
MAX_VAT_RATE_PCT = 30.0


def _validate_base_cap(
    commission_base: Optional[str],
    base_cap_amount: Optional[float],
) -> None:
    """base_cap_amount caps the BASE (commission payable on tuition up to
    some amount) -- distinct from commission_cap_amount, which caps the
    COMMISSION itself. Required exactly when commission_base is
    capped_amount, rejected otherwise; conflating these into one field
    would silently poison the computation.
    """
    if commission_base == "capped_amount" and base_cap_amount is None:
        raise HTTPException(
            400,
            "base_cap_amount is required when commission_base is capped_amount",
        )

    if commission_base != "capped_amount" and base_cap_amount is not None:
        raise HTTPException(
            400,
            "base_cap_amount is only valid when commission_base is capped_amount",
        )


def _validate_tax_rate_override(
    tax_treatment: Optional[str],
    tax_rate_override: Optional[float],
) -> None:
    """gst_10_au, gst_18_in, zero_rated_export and none all have a rate
    fixed by definition (see TAX_TREATMENT_RATES) -- not a guess, a
    restatement of an already-selected, already-verified regime. vat has
    no universal rate (roughly 5-27% by country), so applying any fixed
    percentage for it would be asserting an unverified tax position: for
    vat, the rate is the agency's own assertion, made with its CA -- the
    system only performs the arithmetic on the number it's given.
    tax_rate_override is a PERCENTAGE NUMBER (18.5 means 18.5%, same
    convention as rate_value), bounds-checked here so a typo can never
    reach tax math: exactly 0 is rejected (use zero_rated_export or none
    instead of a "0% vat"), and anything above MAX_VAT_RATE_PCT is rejected
    as implausible.
    """
    if tax_treatment == "vat" and tax_rate_override is None:
        raise HTTPException(
            400,
            "tax_rate_override is required when tax_treatment is vat (no universal VAT rate exists)",
        )

    if tax_treatment != "vat" and tax_rate_override is not None:
        raise HTTPException(
            400,
            "tax_rate_override is only valid when tax_treatment is vat",
        )

    if tax_treatment == "vat" and tax_rate_override is not None:
        if tax_rate_override <= 0:
            raise HTTPException(
                400,
                "tax_rate_override must be greater than 0; use zero_rated_export or none for a 0% treatment instead",
            )

        if tax_rate_override > MAX_VAT_RATE_PCT:
            raise HTTPException(
                400,
                f"tax_rate_override {tax_rate_override} exceeds the maximum plausible VAT rate ({MAX_VAT_RATE_PCT}%); check for a data-entry error",
            )


@router.get("/commission/rate-cards")
async def list_rate_cards(
    partner_id: Optional[str] = None,
    university_id: Optional[str] = None,
    program_level: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"tenant_id": user["tenant_id"]}

    if partner_id is not None:
        q["partner_id"] = partner_id

    if university_id:
        q["university_id"] = university_id

    if program_level:
        q["program_level"] = program_level

    return await paginate(db.rate_cards, q, "effective_from", -1, limit, offset, legacy_cap=1000)


@router.post("/commission/rate-cards")
async def create_rate_card(
    payload: RateCardCreate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    # partner_id is mandatory on the model, but a typo'd id would still mint
    # a rate card no case could ever resolve against -- the same dead-code
    # problem as a nullable partner_id, just in a new shape. Validate it
    # references a real partner in this tenant, same as case creation does.
    partner = await db.partners.find_one(
        {"id": payload.partner_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not partner:
        raise HTTPException(404, "Partner not found")

    _validate_base_cap(payload.commission_base, payload.base_cap_amount)
    _validate_tax_rate_override(payload.tax_treatment, payload.tax_rate_override)

    now = now_iso()
    effective_from = payload.effective_from or now
    key_filter = {
        "tenant_id": user["tenant_id"],
        "partner_id": payload.partner_id,
        "university_id": payload.university_id,
        "program_level": payload.program_level,
        "intake": payload.intake,
        "$or": [{"effective_to": None}, {"effective_to": {"$gt": effective_from}}],
    }

    await db.rate_cards.update_many(
        key_filter,
        {"$set": {"effective_to": effective_from, "updated_at": now}},
    )

    doc = {
        "id": str(uuid.uuid4()),
        "tenant_id": user["tenant_id"],
        "partner_id": payload.partner_id,
        "university_id": payload.university_id,
        "university_name": payload.university_name,
        "program_level": payload.program_level,
        "intake": payload.intake,
        "rate_type": payload.rate_type,
        "rate_value": payload.rate_value,
        "currency": payload.currency,
        "effective_from": effective_from,
        "effective_to": payload.effective_to,
        "commission_base": payload.commission_base,
        "base_cap_amount": payload.base_cap_amount,
        "commission_cap_amount": payload.commission_cap_amount,
        "tax_treatment": payload.tax_treatment,
        "tax_rate_override": payload.tax_rate_override,
        "created_at": now,
        "updated_at": now,
        "created_by": user["id"],
    }

    await db.rate_cards.insert_one(doc)
    doc.pop("_id", None)

    return doc


@router.get("/commission/rate-cards/{rate_card_id}")
async def get_rate_card(
    rate_card_id: str,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    rc = await db.rate_cards.find_one(
        {"id": rate_card_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not rc:
        raise HTTPException(404, "Rate card not found")

    return rc


@router.put("/commission/rate-cards/{rate_card_id}")
async def update_rate_card(
    rate_card_id: str,
    payload: RateCardUpdate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": rate_card_id, "tenant_id": user["tenant_id"]}
    existing = await db.rate_cards.find_one(q, {"_id": 0})

    if not existing:
        raise HTTPException(404, "Rate card not found")

    payload_fields = payload.model_dump(exclude_unset=True)
    # The four new fields allow explicit-null clearing (needed to, e.g.,
    # clear base_cap_amount when moving commission_base away from
    # capped_amount); every other field keeps the established
    # filter-out-None behavior so existing update semantics don't change.
    new_field_names = {
        "commission_base",
        "base_cap_amount",
        "commission_cap_amount",
        "tax_treatment",
        "tax_rate_override",
    }
    updates = {
        k: v
        for k, v in payload_fields.items()
        if k not in new_field_names and v is not None
    }

    for field in new_field_names:
        if field in payload_fields:
            updates[field] = payload_fields[field]

    # Validate against the EFFECTIVE state (existing row + this update
    # merged), not just the payload in isolation -- a payload that only
    # touches base_cap_amount must still be checked against whatever
    # commission_base the row already has.
    effective_commission_base = updates.get(
        "commission_base",
        existing.get("commission_base"),
    )
    effective_base_cap = updates.get(
        "base_cap_amount",
        existing.get("base_cap_amount"),
    )
    effective_tax_treatment = updates.get(
        "tax_treatment",
        existing.get("tax_treatment"),
    )
    effective_tax_rate_override = updates.get(
        "tax_rate_override",
        existing.get("tax_rate_override"),
    )

    _validate_base_cap(effective_commission_base, effective_base_cap)
    _validate_tax_rate_override(effective_tax_treatment, effective_tax_rate_override)

    updates["updated_at"] = now_iso()

    await db.rate_cards.update_one(q, {"$set": updates})

    return await db.rate_cards.find_one(q, {"_id": 0})


async def resolve_rate_card(
    tenant_id: str,
    partner_id: str,  # always a real id now -- both cases and rate cards require one
    university_id: str,
    program_level: str,
    intake: Optional[str],
    as_of: Optional[str] = None,
) -> Optional[dict]:
    as_of = as_of or now_iso()
    base_filter = {
        "tenant_id": tenant_id,
        "partner_id": partner_id,
        "university_id": university_id,
        "program_level": program_level,
        "effective_from": {"$lte": as_of},
        "$or": [{"effective_to": None}, {"effective_to": {"$gt": as_of}}],
    }

    if intake:
        exact = await db.rate_cards.find_one(
            {**base_filter, "intake": intake},
            {"_id": 0},
        )

        if exact:
            return exact

    return await db.rate_cards.find_one(
        {**base_filter, "intake": None},
        {"_id": 0},
    )


from models.commission import CommissionCaseCreate, DisruptionEventRequest  # noqa: E402

_CLOSING_EVENTS = {
    "visa_refused": "closed_no_commission",
    "withdrawal_before_census": "closed_no_commission",
    "student_chose_another_offer": "closed_no_commission",
}


def _compute_expected_commission(
    rate_card: dict,
    fee_base: Optional[dict],
    terms: dict,
) -> Optional[dict]:
    """Item 15's exact order of operations:
      1. base_used = min(fee_base, base_cap_amount) when commission_base
         is capped_amount, else fee_base unchanged.
      2. commission = rate_value% of base_used (percentage) or rate_value
         itself (flat_amount) -- base capping never applies to a flat
         rate, there is no base being multiplied.
      3. commission = min(commission, commission_cap_amount) when set --
         independent of and applied after any base capping.
      4. round commission to 2dp.
    Legacy rate cards (commission_base/base_cap_amount/commission_cap_amount
    all absent) skip steps 1 and 3 entirely by construction, computing
    exactly as before this change. The five non-capped_amount
    commission_base values are purely declarative here -- they change
    nothing in this arithmetic, only what the counsellor is told to enter
    as fee_base and what a base dispute is evidenced against.
    base_used is returned alongside the final amount so a claim raised
    from this can store the intermediate figure for reproducibility.
    """
    commission_base = rate_card.get("commission_base")
    base_cap_amount = rate_card.get("base_cap_amount")
    commission_cap_amount = rate_card.get("commission_cap_amount")

    if rate_card["rate_type"] == "flat_amount":
        commission = D(rate_card["rate_value"])
        currency = rate_card["currency"]
        base_used = None
    elif rate_card["rate_type"] == "percentage" and fee_base:
        base_used = D(fee_base["amount"])
        if commission_base == "capped_amount" and base_cap_amount is not None:
            base_used = min(base_used, D(base_cap_amount))
        commission = base_used * D(rate_card["rate_value"]) / D(100)
        currency = fee_base["currency"]
    else:
        return None
    if commission_cap_amount is not None:
        commission = min(commission, D(commission_cap_amount))
    return {
        "amount": money(commission),
        "currency": currency,
        "contracted_payment_terms": terms,
        "base_used": money(base_used) if base_used is not None else None,
    }


@router.post("/commission/cases")
async def create_commission_case(
    payload: CommissionCaseCreate,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    tenant_id = user["tenant_id"]
    partner = await db.partners.find_one(
        {"id": payload.payer_partner_id, "tenant_id": tenant_id},
        {"_id": 0},
    )

    if not partner:
        raise HTTPException(404, "Payer partner not found")

    now = now_iso()
    terms = partner.get("default_payment_terms") or {
        "net_days": 60,
        "anchor": "claim_raised",
    }
    rate_card = await resolve_rate_card(
        tenant_id,
        payload.payer_partner_id,
        payload.university_id,
        payload.program_level,
        payload.intake,
        as_of=now,
    )
    rate_missing = rate_card is None
    fee_base = payload.fee_base.model_dump() if payload.fee_base else None
    expected_commission = (
        _compute_expected_commission(rate_card, fee_base, terms) if rate_card else None
    )
    dupes = await db.commission_cases.find(
        {
            "tenant_id": tenant_id,
            "student_id": payload.student_id,
            "university_id": payload.university_id,
            "program_type": payload.program_type,
            "intake": payload.intake,
            "payer_partner_id": {"$ne": payload.payer_partner_id},
        },
        {"_id": 0, "id": 1},
    ).to_list(50)
    case_id = str(uuid.uuid4())
    possible_duplicate = len(dupes) > 0
    disruption_events = []

    if possible_duplicate:
        disruption_events.append(
            {
                "at": now,
                "by": user["full_name"],
                "event_type": "possible_duplicate_flagged",
                "meta": {"matched_case_ids": [d["id"] for d in dupes]},
            }
        )

        for d in dupes:
            await db.commission_cases.update_one(
                {"id": d["id"], "tenant_id": tenant_id},
                {
                    "$set": {
                        "possible_duplicate": True,
                        "updated_at": now,
                    },
                    "$push": {
                        "disruption_events": {
                            "at": now,
                            "by": user["full_name"],
                            "event_type": "possible_duplicate_flagged",
                            "meta": {"matched_case_ids": [case_id]},
                        }
                    },
                },
            )

    doc = {
        "id": case_id,
        "tenant_id": tenant_id,
        "student_id": payload.student_id,
        "university_id": payload.university_id,
        "university_name": payload.university_name,
        "program_type": payload.program_type,
        "program_level": payload.program_level,
        "intake": payload.intake,
        "payer_partner_id": payload.payer_partner_id,
        "claim_chain": payload.claim_chain,
        "rate_card_id": rate_card["id"] if rate_card else None,
        "rate_missing": rate_missing,
        "fee_base": fee_base,
        "expected_commission": expected_commission,
        "student_journey_stage": "applied",
        "case_status": "open",
        "possible_duplicate": possible_duplicate,
        "claimants": [
            {
                "party_type": "tenant",
                "tenant_id_or_ref": tenant_id,
                "role": "primary",
                "share_pct": 100,
                "status": "active",
            }
        ],
        "disruption_events": disruption_events,
        "created_at": now,
        "updated_at": now,
        "created_by": user["id"],
    }

    await db.commission_cases.insert_one(doc)
    doc.pop("_id", None)

    return doc


@router.get("/commission/cases")
async def list_commission_cases(
    case_status: Optional[str] = None,
    payer_partner_id: Optional[str] = None,
    possible_duplicate: Optional[bool] = None,
    limit: Optional[int] = None,
    offset: int = 0,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"tenant_id": user["tenant_id"]}

    if case_status:
        q["case_status"] = case_status

    if payer_partner_id:
        q["payer_partner_id"] = payer_partner_id

    if possible_duplicate is not None:
        q["possible_duplicate"] = possible_duplicate

    return await paginate(db.commission_cases, q, "created_at", -1, limit, offset)


@router.get("/commission/cases/{case_id}")
async def get_commission_case(
    case_id: str,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    case = await db.commission_cases.find_one(
        {"id": case_id, "tenant_id": user["tenant_id"]},
        {"_id": 0},
    )

    if not case:
        raise HTTPException(404, "Case not found")

    return case


@router.post("/commission/cases/{case_id}/disruption")
async def log_disruption_event(
    case_id: str,
    payload: DisruptionEventRequest,
    user: dict = Depends(require_roles("agency_owner", "manager")),
):
    q = {"id": case_id, "tenant_id": user["tenant_id"]}
    case = await db.commission_cases.find_one(q, {"_id": 0})

    if not case:
        raise HTTPException(404, "Case not found")

    now = now_iso()
    event = {
        "at": now,
        "by": user["full_name"],
        "event_type": payload.event_type,
        "meta": {},
    }
    set_fields = {"updated_at": now}

    if payload.event_type == "deferral":
        if not payload.new_intake:
            raise HTTPException(400, "new_intake is required for a deferral event")

        event["meta"] = {
            "old_intake": case["intake"],
            "new_intake": payload.new_intake,
            "old_rate_card_id": case.get("rate_card_id"),
            # A missing rate and a live expected_commission at once is a
            # contradictory state. Preserve the prior figure here, in
            # history, rather than leaving it live on the case once it may
            # no longer be valid for the new intake.
            "old_expected_commission": case.get("expected_commission"),
        }
        new_rate = await resolve_rate_card(
            user["tenant_id"],
            case["payer_partner_id"],
            case["university_id"],
            case["program_level"],
            payload.new_intake,
            as_of=now,
        )
        set_fields["intake"] = payload.new_intake
        set_fields["student_journey_stage"] = "offer"
        set_fields["rate_card_id"] = new_rate["id"] if new_rate else None
        set_fields["rate_missing"] = new_rate is None
        terms = (case.get("expected_commission") or {}).get(
            "contracted_payment_terms",
            {"net_days": 60, "anchor": "claim_raised"},
        )
        # Always recompute, never leave the old value live: _compute_expected_commission
        # already returns None for a percentage rate with no fee_base, so this
        # one line correctly covers "no new rate", "flat rate", "percentage rate
        # with a fee_base", and "percentage rate with no fee_base yet" alike.
        set_fields["expected_commission"] = (
            _compute_expected_commission(new_rate, case.get("fee_base"), terms)
            if new_rate
            else None
        )

    elif payload.event_type in ("scholarship_or_discount", "partial_fee_payment"):
        if payload.new_fee_base_amount is None:
            raise HTTPException(
                400,
                f"new_fee_base_amount is required for {payload.event_type}",
            )

        old_fee_base = case.get("fee_base")

        if old_fee_base:
            currency = old_fee_base["currency"]
        else:
            # Money code must never guess a currency. With no prior fee_base
            # to inherit from, fall back to the resolved rate card's
            # currency; if there is no rate card either, require the caller
            # to state one explicitly rather than silently defaulting.
            currency = None

            if case.get("rate_card_id"):
                rate_card_for_currency = await db.rate_cards.find_one(
                    {"id": case["rate_card_id"]},
                    {"_id": 0},
                )

                if rate_card_for_currency:
                    currency = rate_card_for_currency["currency"]

            if currency is None:
                if payload.new_fee_base_currency:
                    currency = payload.new_fee_base_currency
                else:
                    raise HTTPException(
                        400,
                        "No prior fee_base and no rate card to infer a currency "
                        "from -- pass new_fee_base_currency explicitly.",
                    )

        new_fee_base = {
            "amount": payload.new_fee_base_amount,
            "currency": currency,
        }
        event["meta"] = {
            "old_fee_base": old_fee_base,
            "new_fee_base": new_fee_base,
        }
        set_fields["fee_base"] = new_fee_base

        if case.get("rate_card_id"):
            rate_card = await db.rate_cards.find_one(
                {"id": case["rate_card_id"]},
                {"_id": 0},
            )

            if rate_card:
                terms = (case.get("expected_commission") or {}).get(
                    "contracted_payment_terms",
                    {"net_days": 60, "anchor": "claim_raised"},
                )
                set_fields["expected_commission"] = _compute_expected_commission(
                    rate_card,
                    new_fee_base,
                    terms,
                )

    elif payload.event_type == "change_of_agent":
        set_fields["case_status"] = "contested"

    elif payload.event_type in _CLOSING_EVENTS:
        set_fields["case_status"] = _CLOSING_EVENTS[payload.event_type]

    if payload.note:
        event["meta"]["note"] = payload.note

    await db.commission_cases.update_one(
        q,
        {
            "$set": set_fields,
            "$push": {"disruption_events": event},
        },
    )

    return await db.commission_cases.find_one(q, {"_id": 0})


@router.get("/commission/overview")
async def commission_overview(user: dict = Depends(require_roles("agency_owner", "manager"))):
    """Owner money view: expected vs claimed vs received, per currency.
    Currencies are never summed together (no FX assertion)."""
    tid = user["tenant_id"]
    cases = await db.commission_cases.find({"tenant_id": tid}, {"_id": 0}).to_list(5000)
    claims = await db.commission_claims.find({"tenant_id": tid}, {"_id": 0}).to_list(5000)
    remits = await db.remittances.find({"tenant_id": tid}, {"_id": 0}).to_list(5000)
    partners = await db.partners.count_documents({"tenant_id": tid})
    by_cur = {}
    def bucket(cur):
        return by_cur.setdefault(cur, {"currency": cur, "expected": 0.0, "claimed": 0.0,
            "received_net": 0.0, "outstanding": 0.0, "overdue": 0.0, "disputed": 0.0})
    for c in cases:
        ec = c.get("expected_commission") or {}
        if ec.get("amount") is not None:
            b = bucket(ec.get("currency") or "USD"); b["expected"] = money(D(b["expected"]) + D(ec["amount"]))
    open_statuses = ("raised", "overdue", "persistent_non_payment", "disputed", "pending_trigger")
    for cl in claims:
        ca = cl.get("claimed_amount") or {}
        if ca.get("amount") is None: continue
        b = bucket(ca.get("currency") or "USD")
        if cl.get("claim_type") != "clawback":
            b["claimed"] = money(D(b["claimed"]) + D(ca["amount"]))
        received = D(cl.get("amount_received_net") or 0)
        b["received_net"] = money(D(b["received_net"]) + received)
        if cl.get("status") in open_statuses:
            outstanding = D(ca["amount"]) - D(cl.get("amount_received_gross") or 0)
            if outstanding > 0:
                b["outstanding"] = money(D(b["outstanding"]) + outstanding)
                if cl.get("status") in ("overdue", "persistent_non_payment"):
                    b["overdue"] = money(D(b["overdue"]) + outstanding)
                if cl.get("status") == "disputed":
                    b["disputed"] = money(D(b["disputed"]) + outstanding)
    return {
        "by_currency": sorted(by_cur.values(), key=lambda x: x["currency"]),
        "counts": {
            "partners": partners, "cases": len(cases), "claims": len(claims),
            "remittances": len(remits),
            "overdue_claims": sum(1 for c in claims if c.get("status") in ("overdue", "persistent_non_payment")),
            "disputed_claims": sum(1 for c in claims if c.get("status") == "disputed"),
            "rate_missing_cases": sum(1 for c in cases if c.get("rate_missing")),
        },
    }
