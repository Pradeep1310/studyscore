"""Pydantic schemas for the integrations subsystem.

These models describe MongoDB document shape only. Persistence and index
management live in `init_db.py`. Business logic (OAuth flows, ingest calls,
worker loop) will be added in later steps.

Design notes:
 - `tenant_id` is the codebase-wide UUID string (matches tenants.id in
   server.py:197). The spec references ObjectId; we intentionally align with
   the existing multi-tenant model so tenant scoping stays uniform across
   students, users, reminders, etc.
 - `google_ads` is nested under `tenants.integrations` — deliberately holds
   NO secrets. Refresh tokens live only in `integration_credentials`.
 - `audience_sync_jobs` is a durable queue: at-least-once delivery, backed
   by a unique idempotency_key so retries never double-post to Google.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------
# ENUMS / LITERALS
# ---------------------------------------------------------------------

# Providers wired at the moment. Adding a new one is a two-line change here
# plus a new module under `/app/backend/integrations/{provider}/`.
IntegrationProvider = Literal["google_ads", "meta_ads"]

GoogleAdsConnectionStatus = Literal[
    "disconnected",
    "connected_pending_config",
    "connected",
    "reauth_required",
    "error",
]

MetaAdsConnectionStatus = Literal[
    "disconnected",
    "connected_pending_config",
    "connected",
    "reauth_required",
    "error",
]

AudienceSyncOp = Literal["add", "remove"]

AudienceSyncTrigger = Literal[
    "segment_transition",
    "consent_withdrawal",
    "reconciliation",
    "manual",
]

AudienceSyncStatus = Literal[
    "queued",
    "running",
    "succeeded",
    "failed_retryable",
    "dead_letter",
    "skipped_reauth",
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------
# NESTED SUB-DOCUMENTS
# ---------------------------------------------------------------------

class TosConfirmation(BaseModel):
    """Recorded when the tenant admin ticks the Customer Match ToS box.

    The Data Manager ingest request only asserts
    `termsOfService.customerMatchTermsOfServiceStatus = ACCEPTED`
    when this object exists on the tenant.
    """
    by_user_id: str  # users.id (UUID string)
    at: str          # ISO-8601 timestamp

    @field_validator("by_user_id")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v:
            raise ValueError("by_user_id is required")
        return v


class GoogleAdsLastError(BaseModel):
    """Human-safe last-error record surfaced in the UI card.

    `message_safe` is our MAPPED copy from the Section 11 taxonomy —
    NEVER the raw Google payload (that may contain PII in some failures).
    """
    code: str
    message_safe: str
    at: str  # ISO-8601


# ---------------------------------------------------------------------
# 1. tenants.integrations.google_ads  (embedded, no secrets)
# ---------------------------------------------------------------------

class GoogleAdsIntegration(BaseModel):
    """Nested sub-doc on `tenants.integrations.google_ads`.

    Explicitly stores NO secrets. Refresh tokens are in
    `integration_credentials` only.
    """
    connected: bool = False
    connection_status: GoogleAdsConnectionStatus = "disconnected"

    # 10-digit Google Ads customer ID, stripped of dashes. Regex ^\d{10}$
    # enforced at the route boundary (§6.2). Stored as string to preserve
    # any leading zeros and avoid JS int64 precision issues on the FE.
    google_customer_id: Optional[str] = None

    # Set only when the tenant reaches the ads account through a
    # manager (MCC) account. Advanced field, hidden by default in UI.
    login_account_id: Optional[str] = None

    # Numeric Customer Match list id, stored as string (avoid int64 in JS).
    user_list_id: Optional[str] = None

    tos_confirmed: Optional[TosConfirmation] = None

    # Human-readable email used for the "connected as" line in the UI.
    connected_email: Optional[str] = None
    connected_by_user_id: Optional[str] = None

    connected_at: Optional[str] = None
    last_sync_at: Optional[str] = None

    last_error: Optional[GoogleAdsLastError] = None

    @classmethod
    def default(cls) -> "GoogleAdsIntegration":
        """Default sub-doc inserted into every tenant on migration."""
        return cls()

    @classmethod
    def default_mongo(cls) -> dict:
        """Same as default() but as the dict shape stored in MongoDB.

        Nulls are preserved so the field is explicit rather than missing —
        this simplifies UI-side hydration (no null-vs-undefined ambiguity).
        """
        return cls.default().model_dump()


# ---------------------------------------------------------------------
# 2. integration_credentials  (isolated collection, secrets only)
# ---------------------------------------------------------------------

class IntegrationCredentialCreate(BaseModel):
    """Payload passed to token_vault.upsert(). Only the vault writes here."""
    tenant_id: str
    provider: IntegrationProvider
    ciphertext: str            # base64
    nonce: str                 # base64 (12 raw bytes → 16 base64 chars)
    key_version: int


class IntegrationCredentialRecord(IntegrationCredentialCreate):
    """Full Mongo document shape (read side)."""
    created_at: str            # ISO-8601
    rotated_at: Optional[str] = None


# ---------------------------------------------------------------------
# 3. audience_sync_jobs  (durable queue + audit trail)
# ---------------------------------------------------------------------

class QuarantinedStudentRef(BaseModel):
    """A student whose identifiers could not be normalized (spec §9.3)."""
    student_id: str
    reason: Literal[
        "no_email_or_phone",
        "unparseable_phone",
        "unparseable_email",
        "consent_missing",
    ]


class AudienceSyncJob(BaseModel):
    """Durable job document for the sync worker.

    Idempotency:
        `idempotency_key` = sha256(tenant_id | provider | op | user_list_id
                                    | sorted(student_ids) | flush_window_bucket)
        Unique index prevents duplicate CREATION. The worker's atomic
        find_one_and_update claim on `status` prevents duplicate EXECUTION.
    """
    id: str                                     # UUID string, mirrors codebase convention
    tenant_id: str
    provider: IntegrationProvider = "google_ads"
    op: AudienceSyncOp
    trigger: AudienceSyncTrigger

    student_ids: list[str] = Field(default_factory=list)
    identifier_count: int = 0
    quarantined_student_ids: list[QuarantinedStudentRef] = Field(default_factory=list)

    idempotency_key: str

    status: AudienceSyncStatus = "queued"
    attempts: int = 0
    next_attempt_at: str                        # ISO-8601 (worker claim condition)

    last_error: Optional[dict] = None           # safe_record() from error taxonomy
    google_request_id: Optional[str] = None     # returned by Data Manager API

    created_at: str = Field(default_factory=_now_iso)
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


# ---------------------------------------------------------------------
# Helpers for other modules
# ---------------------------------------------------------------------

def new_google_ads_integration_dict() -> dict:
    """Convenience — returns the default sub-doc for tenant migration."""
    return GoogleAdsIntegration.default_mongo()


# ---------------------------------------------------------------------
# 4. tenants.integrations.meta_ads  (embedded, no secrets)
# ---------------------------------------------------------------------

class MetaAdsLastError(BaseModel):
    code: str
    message_safe: str
    at: str  # ISO-8601


class MetaAdsIntegration(BaseModel):
    """Nested sub-doc on `tenants.integrations.meta_ads`.

    Explicitly stores NO secrets. Long-lived access tokens live in
    `integration_credentials` only.
    """
    connected: bool = False
    connection_status: MetaAdsConnectionStatus = "disconnected"

    # Numeric ad-account id (Meta ads platform), stored as string with leading
    # `act_` prefix trimmed at the boundary. Preserves precision.
    ad_account_id: Optional[str] = None

    # Numeric Custom Audience id, stored as string.
    custom_audience_id: Optional[str] = None

    # Business Manager id (optional but Meta's ToS-audience endpoint prefers it).
    business_id: Optional[str] = None

    tos_confirmed: Optional[TosConfirmation] = None

    connected_email: Optional[str] = None
    connected_by_user_id: Optional[str] = None

    connected_at: Optional[str] = None
    last_sync_at: Optional[str] = None
    last_error: Optional[MetaAdsLastError] = None

    @classmethod
    def default(cls) -> "MetaAdsIntegration":
        return cls()

    @classmethod
    def default_mongo(cls) -> dict:
        return cls.default().model_dump()


def new_meta_ads_integration_dict() -> dict:
    return MetaAdsIntegration.default_mongo()
