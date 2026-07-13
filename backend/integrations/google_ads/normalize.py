"""Identity normalization + one-way SHA-256 hashing.

All normalization + hashing happens INSIDE our infrastructure. Only
lowercase-hex SHA-256 digests of normalized values leave the platform —
raw emails and phones never appear in any outbound payload.

Hashing is one-way pseudonymization. Legally, hashed identifiers are
still personal data under DPDP / GDPR, which is why the log-redaction
filter (`log_redaction.py`) treats the hashes themselves as sensitive.

Spec references: §9.1 (normalization rules) · §9.3 (quarantine) · §9.4
(golden test vectors — see /app/backend/tests/test_google_normalize.py).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Literal, Optional

# ---------- constants ----------------------------------------------

GMAIL_DOMAINS = {"gmail.com", "googlemail.com"}

# Reasons surfaced on `audience_sync_jobs.quarantined_student_ids`.
QuarantineReason = Literal[
    "no_email_or_phone",     # student has neither field
    "unparseable_phone",     # phone present but does not match India rules
    "unparseable_email",     # email present but malformed
    "consent_missing",       # marketing_consent.granted is false / missing
    "under_18",              # is_minor is True — absolute block, ignores consent
]


# ---------- data classes -------------------------------------------

@dataclass(frozen=True)
class HashedIdentifier:
    """Container the Data Manager payload builder consumes.

    Fields map 1:1 to `userIdentifiers[]` entries in the request body.
    Only ONE of email_sha256 / phone_sha256 is populated per instance
    to keep audit trails clean; the payload builder wraps both when the
    student has both.
    """
    email_sha256: Optional[str] = None
    phone_sha256: Optional[str] = None


@dataclass(frozen=True)
class NormalizationResult:
    """Return type of `normalize_student()`.

    identifiers is `None` when the student produced NOTHING usable;
    otherwise a list of HashedIdentifier objects (usually 1 or 2 —
    one for email, one for phone).
    """
    identifiers: Optional[list[HashedIdentifier]]
    quarantine_reason: Optional[QuarantineReason]


# ---------- SHA-256 -----------------------------------------------

def sha256_hex(value: str) -> str:
    """UTF-8 → SHA-256 → lowercase hex. Matches `encoding: HEX` in the API."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# ---------- Email normalization -----------------------------------

_EMAIL_RX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def normalize_email(raw: Optional[str]) -> Optional[str]:
    """Lowercase + trim + Gmail dot removal.

    Returns None for malformed input — the caller should quarantine.
    Deliberately conservative: we DO NOT try to canonicalise unicode
    domains, plus-addressing, or any provider beyond Gmail/Googlemail.
    Google's own Data Manager formatting guide is authoritative on this;
    over-cleaning risks losing legitimate matches.
    """
    if not raw:
        return None
    e = raw.strip().lower()
    if not _EMAIL_RX.match(e):
        return None
    # rpartition guarantees exactly one @-split even for weird cases
    local, _, domain = e.rpartition("@")
    if domain in GMAIL_DOMAINS:
        local = local.replace(".", "")
    return f"{local}@{domain}" if local else None


# ---------- Phone normalization (India default) -------------------

_ONLY_DIGITS_RX = re.compile(r"\D")


def normalize_phone_india_default(raw: Optional[str]) -> Optional[str]:
    """E.164 normaliser with India (+91) inference rules from spec §9.1.

    Matrix:
        starts with "+"       → strip non-digits, keep the leading +
        10 raw digits         → prefix +91
        11 digits starting 0  → drop leading 0, prefix +91
        12 digits starting 91 → prefix +
        anything else         → None (quarantine as unparseable_phone)
    """
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None
    digits = _ONLY_DIGITS_RX.sub("", s)
    if not digits:
        return None

    if s.startswith("+"):
        return "+" + digits
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 11 and digits.startswith("0"):
        return "+91" + digits[1:]
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    return None


# ---------- Student-level normalization ---------------------------

def normalize_student(student: dict) -> NormalizationResult:
    """Produce the hashed identifiers for one student document.

    Consent gating happens HERE, not at the caller, so every entry point
    (the segment-change trigger, the reconciliation job, the manual
    resync button) inherits the same rule. Consent-missing quarantine
    is a soft-fail: the record is preserved in the job's audit trail.
    """
from typing import Dict, Any, Optional
from pydantic import BaseModel

class NormalizationResult(BaseModel):
    identifiers: Optional[dict] = None
    quarantine_reason: Optional[str] = None

def evaluate_student_status(student: Dict[str, Any]) -> Optional[NormalizationResult]:
    """
    Evaluates a student record for age restrictions and extracts marketing consent.
    """
    # Check if the student is a minor
    if student.get("is_minor") is True:
        return NormalizationResult(
            identifiers=None, 
            quarantine_reason="under_18"
        )
    
    # Extract marketing consent safely from nested dictionary
    consent = (student.get("marketing_consent") or {}).get("granted", False)
    
    # Process further or return based on your pipeline requirements
    return None
    
    consent = (student.get("marketing_consent") or {}).get("granted", False)
    if not consent:
        return NormalizationResult(identifiers=None, quarantine_reason="consent_missing")

    identifiers: list[HashedIdentifier] = []
    email_raw = student.get("email")
    phone_raw = student.get("phone")

    email_parse_attempted = bool(email_raw and email_raw.strip())
    phone_parse_attempted = bool(phone_raw and phone_raw.strip())

    if email_parse_attempted:
        norm_email = normalize_email(email_raw)
        if norm_email:
            identifiers.append(HashedIdentifier(email_sha256=sha256_hex(norm_email)))
        # Malformed email alone doesn't fail the student — we still try phone.

    if phone_parse_attempted:
        norm_phone = normalize_phone_india_default(phone_raw)
        if norm_phone:
            identifiers.append(HashedIdentifier(phone_sha256=sha256_hex(norm_phone)))

    if identifiers:
        return NormalizationResult(identifiers=identifiers, quarantine_reason=None)

    # Nothing landed. Choose the most informative reason for the audit log:
    #   both attempted → unparseable_phone (higher-signal failure)
    #   only one attempted → point at that one
    #   neither attempted → no_email_or_phone
    if phone_parse_attempted and not email_parse_attempted:
        return NormalizationResult(identifiers=None, quarantine_reason="unparseable_phone")
    if email_parse_attempted and not phone_parse_attempted:
        return NormalizationResult(identifiers=None, quarantine_reason="unparseable_email")
    if phone_parse_attempted and email_parse_attempted:
        return NormalizationResult(identifiers=None, quarantine_reason="unparseable_phone")
    return NormalizationResult(identifiers=None, quarantine_reason="no_email_or_phone")


def normalize_batch(students: list[dict]) -> tuple[list[tuple[str, HashedIdentifier]], list[dict]]:
    """Batch helper for the worker.

    Returns:
        identifiers  — list of (student_id, HashedIdentifier) tuples. A single
                       student MAY contribute two rows (one email, one phone)
                       so the flattened list is fed straight into the Data
                       Manager payload builder.
        quarantined  — list of {student_id, reason} dicts for the job doc.
    """
    identifiers: list[tuple[str, HashedIdentifier]] = []
    quarantined: list[dict] = []
    for s in students:
        res = normalize_student(s)
        if res.identifiers:
            for hi in res.identifiers:
                identifiers.append((s["id"], hi))
        else:
            quarantined.append({"student_id": s["id"], "reason": res.quarantine_reason})
    return identifiers, quarantined
