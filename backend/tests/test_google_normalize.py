"""Golden-vector tests for normalization + hashing.

Spec §9.4 pins these vectors — do not modify without updating the spec.
"""
import hashlib

from integrations.google_ads.normalize import (
    normalize_email,
    normalize_phone_india_default,
    normalize_student,
    normalize_batch,
    sha256_hex,
)


# =====================================================================
# EMAIL RULES
# =====================================================================

def test_email_lowercase_and_trim():
    assert normalize_email("  User@Example.COM  ") == "user@example.com"


def test_email_gmail_dot_stripped():
    assert normalize_email("john.doe@gmail.com") == "johndoe@gmail.com"
    assert normalize_email("j.o.h.n.doe@gmail.com") == "johndoe@gmail.com"


def test_email_googlemail_dot_stripped():
    # Googlemail.com uses same rule as Gmail
    assert normalize_email("john.doe@googlemail.com") == "johndoe@googlemail.com"


def test_email_non_gmail_dots_preserved():
    # Dots are meaningful for every other provider
    assert normalize_email("john.doe@example.com") == "john.doe@example.com"
    assert normalize_email("first.last@outlook.com") == "first.last@outlook.com"


def test_email_malformed_returns_none():
    for bad in ["", None, "not-an-email", "@nolocal.com", "no-at-sign", "user@", "user@dom"]:
        assert normalize_email(bad) is None


def test_email_sha256_hex_stability():
    # Golden vector: the sha256 of normalized "test@gmail.com" is stable forever.
    norm = normalize_email("Test@gmail.com")
    assert norm == "test@gmail.com"
    expected = hashlib.sha256(b"test@gmail.com").hexdigest()
    assert sha256_hex(norm) == expected


def test_email_gmail_dot_stability():
    # Two dotted variants of the same Gmail address MUST produce the same hash
    h1 = sha256_hex(normalize_email("john.doe@gmail.com"))
    h2 = sha256_hex(normalize_email("j.o.h.n.d.o.e@gmail.com"))
    h3 = sha256_hex(normalize_email("johndoe@gmail.com"))
    assert h1 == h2 == h3


# =====================================================================
# PHONE RULES (India default)
# =====================================================================

def test_phone_e164_passthrough():
    assert normalize_phone_india_default("+919876543210") == "+919876543210"
    assert normalize_phone_india_default("+1 415 555 1234") == "+14155551234"


def test_phone_10_digits_gets_plus_91():
    assert normalize_phone_india_default("9876543210") == "+919876543210"
    assert normalize_phone_india_default("98765 43210") == "+919876543210"
    assert normalize_phone_india_default("98765-43210") == "+919876543210"


def test_phone_11_digits_starting_zero():
    # Old India convention: 09876543210 -> +919876543210
    assert normalize_phone_india_default("09876543210") == "+919876543210"


def test_phone_12_digits_starting_91():
    assert normalize_phone_india_default("919876543210") == "+919876543210"


def test_phone_unparseable_returns_none():
    for bad in ["", None, "not-a-phone", "12345", "abcdefghij", "555"]:
        assert normalize_phone_india_default(bad) is None


def test_phone_normalized_value_stability():
    # Golden: 8 different input formats must collapse to the same E.164 output
    inputs = [
        "+919876543210",
        "919876543210",
        "9876543210",
        "09876543210",
        "+91 9876543210",
        "+91-98765-43210",
        "9876 543 210",
        "(0) 98765 43210",
    ]
    normalized = [normalize_phone_india_default(x) for x in inputs]
    assert all(n == "+919876543210" for n in normalized), normalized


# =====================================================================
# STUDENT-LEVEL NORMALIZATION + QUARANTINE
# =====================================================================

def _student(**kw):
    base = {
        "id": "s1", "tenant_id": "t1",
        "marketing_consent": {"granted": True},
    }
    base.update(kw)
    return base


def test_student_email_and_phone_both_hashed():
    s = _student(email="Test@gmail.com", phone="9876543210")
    r = normalize_student(s)
    assert r.quarantine_reason is None
    assert len(r.identifiers) == 2
    assert r.identifiers[0].email_sha256 == sha256_hex("test@gmail.com")
    assert r.identifiers[1].phone_sha256 == sha256_hex("+919876543210")


def test_student_email_only():
    r = normalize_student(_student(email="test@gmail.com"))
    assert r.quarantine_reason is None
    assert len(r.identifiers) == 1
    assert r.identifiers[0].email_sha256 is not None
    assert r.identifiers[0].phone_sha256 is None


def test_student_no_identifiers_quarantined():
    r = normalize_student(_student())
    assert r.identifiers is None
    assert r.quarantine_reason == "no_email_or_phone"


def test_student_bad_email_only_quarantined_as_email():
    r = normalize_student(_student(email="not-an-email"))
    assert r.identifiers is None
    assert r.quarantine_reason == "unparseable_email"


def test_student_bad_phone_only_quarantined_as_phone():
    r = normalize_student(_student(phone="not-a-number"))
    assert r.identifiers is None
    assert r.quarantine_reason == "unparseable_phone"


def test_student_consent_missing_quarantined():
    """Spec §10 — no consent flag → hard skip, tenant-facing reason."""
    r = normalize_student({
        "id": "s1", "tenant_id": "t1",
        "email": "test@gmail.com",
        "marketing_consent": {"granted": False},
    })
    assert r.identifiers is None
    assert r.quarantine_reason == "consent_missing"


def test_student_consent_field_absent_treated_as_missing():
    r = normalize_student({"id": "s1", "tenant_id": "t1", "email": "test@gmail.com"})
    assert r.quarantine_reason == "consent_missing"


def test_normalize_batch_splits_survivors_and_quarantines():
    students = [
        _student(id="ok1", email="test@gmail.com"),
        _student(id="ok2", phone="9876543210"),
        _student(id="bad1"),                     # no_email_or_phone
        _student(id="bad2", phone="not-real"),   # unparseable_phone
    ]
    ids, quar = normalize_batch(students)
    assert len(ids) == 2
    assert {sid for sid, _ in ids} == {"ok1", "ok2"}
    assert len(quar) == 2
    assert {q["student_id"] for q in quar} == {"bad1", "bad2"}
    assert {q["reason"] for q in quar} == {"no_email_or_phone", "unparseable_phone"}
