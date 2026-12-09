"""Behavioral tests for the Commission Case Platform (backend/routes/commission.py).Runs against the real route/business logic with only the database andclock swapped for in-memory test doubles (see conftest.py) -- these are nottests of a reimplementation, they exercise the actual production code paththrough FastAPI's real request/response cycle via TestClient."""


def _make_partner(client, name="ApplyBoard", type="aggregator"):
    r = client.post("/commission/partners", json={"name": name, "type": type})
    assert r.status_code == 200, r.text
    return r.json()


def test_create_partner_and_duplicate_rejection(client):
    p = _make_partner(client, name="ApplyBoard")
    assert p["name_normalized"] == "applyboard"

    r = client.post(
        "/commission/partners",
        json={"name": "Applyboard ", "type": "aggregator"},
    )
    assert r.status_code == 409


def test_rate_card_requires_partner_id(client):
    r = client.post(
        "/commission/rate-cards",
        json={
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": None,
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )
    assert r.status_code == 422


def test_rate_card_rejects_nonexistent_partner(client):
    r = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": "does-not-exist",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": None,
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )
    assert r.status_code == 404


def test_rate_card_auto_close_cascade(client):
    partner = _make_partner(client)

    r1 = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": None,
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )
    assert r1.status_code == 200
    card1 = r1.json()

    r2 = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": None,
            "rate_type": "percentage",
            "rate_value": 18,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )
    assert r2.status_code == 200
    card2 = r2.json()

    old_card = client.get(f"/commission/rate-cards/{card1['id']}").json()
    assert old_card["effective_to"] == card2["effective_from"]


def test_case_resolves_rate_and_computes_percentage_commission(client):
    partner = _make_partner(client)

    client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": "2026-02",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )

    r = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
            "fee_base": {"amount": 20000, "currency": "AUD"},
        },
    )
    assert r.status_code == 200

    case = r.json()
    assert case["rate_missing"] is False
    assert case["expected_commission"]["amount"] == 3000.0
    assert case["possible_duplicate"] is False


def test_duplicate_detection_is_bidirectional(client):
    partner1 = _make_partner(client, name="ApplyBoard")
    partner2 = _make_partner(client, name="Direct Uni", type="institution_direct")

    r1 = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner1["id"],
            "claim_chain": "aggregator",
        },
    )
    case1 = r1.json()
    assert case1["possible_duplicate"] is False

    r2 = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner2["id"],
            "claim_chain": "direct",
        },
    )
    case2 = r2.json()
    assert case2["possible_duplicate"] is True

    case1_after = client.get(f"/commission/cases/{case1['id']}").json()
    assert case1_after["possible_duplicate"] is True


def test_case_creation_succeeds_even_with_missing_rate(client):
    partner = _make_partner(client)

    r = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-999",
            "university_name": "Unknown Uni",
            "program_type": "Masters of X",
            "program_level": "masters",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
        },
    )
    assert r.status_code == 200
    assert r.json()["rate_missing"] is True


def test_flat_amount_rate_needs_no_fee_base(client):
    partner = _make_partner(client, name="Monash Direct", type="institution_direct")

    client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-2",
            "university_name": "Monash",
            "program_level": "diploma",
            "intake": None,
            "rate_type": "flat_amount",
            "rate_value": 500,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )

    r = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-2",
            "university_name": "Monash",
            "program_type": "Diploma of Business",
            "program_level": "diploma",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "direct",
        },
    )
    case = r.json()
    assert case["rate_missing"] is False
    assert case["expected_commission"]["amount"] == 500


def test_deferral_recomputes_rate_and_preserves_history(client):
    partner = _make_partner(client)

    client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": "2026-02",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )
    client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": "2026-07",
            "rate_type": "percentage",
            "rate_value": 20,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )

    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
            "fee_base": {"amount": 20000, "currency": "AUD"},
        },
    ).json()

    r = client.post(
        f"/commission/cases/{case['id']}/disruption",
        json={
            "event_type": "deferral",
            "new_intake": "2026-07",
        },
    )
    assert r.status_code == 200

    deferred = r.json()
    assert deferred["intake"] == "2026-07"
    assert deferred["expected_commission"]["amount"] == 4000.0
    assert deferred["case_status"] == "open"
    assert deferred["disruption_events"][-1]["meta"]["old_rate_card_id"] == case["rate_card_id"]


def test_deferral_to_unresolvable_intake_clears_expected_commission(client):
    """The bug this guards against: rate_missing=True with a stale, still-live
    expected_commission left over from the old intake is a contradictory state.
    """
    partner = _make_partner(client)

    client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": "2026-02",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )

    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
            "fee_base": {"amount": 20000, "currency": "AUD"},
        },
    ).json()

    assert case["expected_commission"]["amount"] == 3000.0

    r = client.post(
        f"/commission/cases/{case['id']}/disruption",
        json={
            "event_type": "deferral",
            "new_intake": "2099-99",  # deliberately unresolvable
        },
    )
    assert r.status_code == 200

    deferred = r.json()
    assert deferred["rate_missing"] is True
    assert deferred["expected_commission"] is None

    old_ec = deferred["disruption_events"][-1]["meta"]["old_expected_commission"]
    assert old_ec is not None and old_ec["amount"] == 3000.0


def test_visa_refused_closes_case(client):
    partner = _make_partner(client)

    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
        },
    ).json()

    r = client.post(
        f"/commission/cases/{case['id']}/disruption",
        json={"event_type": "visa_refused"},
    )
    assert r.status_code == 200
    assert r.json()["case_status"] == "closed_no_commission"


def test_currency_inherits_from_prior_fee_base(client):
    partner = _make_partner(client)

    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
            "fee_base": {"amount": 20000, "currency": "AUD"},
        },
    ).json()

    r = client.post(
        f"/commission/cases/{case['id']}/disruption",
        json={
            "event_type": "scholarship_or_discount",
            "new_fee_base_amount": 18000,
        },
    )
    assert r.status_code == 200
    assert r.json()["fee_base"]["currency"] == "AUD"


def test_currency_inherits_from_rate_card_when_no_prior_fee_base(client):
    partner = _make_partner(client)

    client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": "2026-02",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "none",
        },
    )

    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
            # deliberately no fee_base
        },
    ).json()

    assert case["fee_base"] is None

    r = client.post(
        f"/commission/cases/{case['id']}/disruption",
        json={
            "event_type": "partial_fee_payment",
            "new_fee_base_amount": 5000,
        },
    )
    assert r.status_code == 200
    assert r.json()["fee_base"]["currency"] == "AUD"


def test_currency_rejects_when_unresolvable_and_no_explicit_currency(client):
    partner = _make_partner(client)

    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-999",
            "university_name": "Unknown Uni",
            "program_type": "Masters of X",
            "program_level": "masters",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
        },
    ).json()

    assert case["rate_missing"] is True

    r = client.post(
        f"/commission/cases/{case['id']}/disruption",
        json={
            "event_type": "scholarship_or_discount",
            "new_fee_base_amount": 1000,
        },
    )
    assert r.status_code == 400


def test_currency_accepts_explicit_currency_when_unresolvable(client):
    partner = _make_partner(client)

    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-999",
            "university_name": "Unknown Uni",
            "program_type": "Masters of X",
            "program_level": "masters",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
        },
    ).json()

    r = client.post(
        f"/commission/cases/{case['id']}/disruption",
        json={
            "event_type": "scholarship_or_discount",
            "new_fee_base_amount": 1000,
            "new_fee_base_currency": "INR",
        },
    )
    assert r.status_code == 200
    assert r.json()["fee_base"]["currency"] == "INR"


# --- Item 15: rate card tax/commission-base fields -------------------------


def test_commission_base_and_tax_treatment_required(client):
    partner = _make_partner(client)
    r = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
        },
    )
    assert r.status_code == 422, r.text


def test_capped_amount_requires_base_cap_amount(client):
    partner = _make_partner(client)
    r = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "capped_amount",
            "tax_treatment": "none",
        },
    )
    assert r.status_code == 400, r.text
    assert "base_cap_amount" in r.text


def test_base_cap_amount_rejected_when_not_capped(client):
    partner = _make_partner(client)
    r = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "base_cap_amount": 5000,
            "tax_treatment": "none",
        },
    )
    assert r.status_code == 400, r.text


def test_capped_amount_caps_base_before_rate_applied(client):
    partner = _make_partner(client)
    client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": "2026-02",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "capped_amount",
            "base_cap_amount": 10000,
            "tax_treatment": "none",
        },
    )
    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
            "fee_base": {"amount": 20000, "currency": "AUD"},
        },
    ).json()
    # base capped at 10000, 15% of 10000 = 1500, not 15% of 20000 = 3000
    assert case["expected_commission"]["amount"] == 1500.0
    assert case["expected_commission"]["base_used"] == 10000.0


def test_commission_cap_amount_caps_after_rate_applied(client):
    partner = _make_partner(client)
    client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "intake": "2026-02",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "full_program_tuition",
            "commission_cap_amount": 2000,
            "tax_treatment": "none",
        },
    )
    case = client.post(
        "/commission/cases",
        json={
            "student_id": "stu-1",
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_type": "Bachelor of IT",
            "program_level": "bachelors",
            "intake": "2026-02",
            "payer_partner_id": partner["id"],
            "claim_chain": "aggregator",
            "fee_base": {"amount": 20000, "currency": "AUD"},
        },
    ).json()
    # 15% of 20000 = 3000, capped at 2000
    assert case["expected_commission"]["amount"] == 2000.0


def test_vat_requires_override(client):
    partner = _make_partner(client)
    r = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "vat",
        },
    )
    assert r.status_code == 400, r.text


def test_vat_rejects_implausible_typo(client):
    partner = _make_partner(client)
    r = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "vat",
            "tax_rate_override": 185,
        },
    )
    assert r.status_code == 400, r.text
    assert "exceeds the maximum" in r.text


def test_vat_rejects_zero(client):
    partner = _make_partner(client)
    r = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "vat",
            "tax_rate_override": 0,
        },
    )
    assert r.status_code == 400, r.text


def test_vat_accepts_valid_rate(client):
    partner = _make_partner(client)
    r = client.post(
        "/commission/rate-cards",
        json={
            "partner_id": partner["id"],
            "university_id": "uni-1",
            "university_name": "Deakin",
            "program_level": "bachelors",
            "rate_type": "percentage",
            "rate_value": 15,
            "currency": "AUD",
            "commission_base": "first_year_tuition",
            "tax_treatment": "vat",
            "tax_rate_override": 18.5,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["tax_rate_override"] == 18.5


def test_legacy_rate_card_without_tax_fields_still_computes(client):
    # Simulate a pre-existing rate card doc that predates these fields
    # entirely (no commission_base/base_cap_amount/commission_cap_amount/
    # tax_treatment/tax_rate_override keys at all) going through
    # _compute_expected_commission -- must behave exactly as before.
    import routes.commission as commission_module

    rate_card = {
        "id": "legacy-1",
        "rate_type": "percentage",
        "rate_value": 15,
        "currency": "AUD",
    }
    fee_base = {"amount": 20000, "currency": "AUD"}
    result = commission_module._compute_expected_commission(rate_card, fee_base, {})
    assert result["amount"] == 3000.0
