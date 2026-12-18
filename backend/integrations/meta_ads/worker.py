"""Meta Ads async background worker — flusher + Custom Audience delivery.

Mirrors the Google Ads worker with two key differences:
 - Meta uses a LONG-LIVED access token stored in the vault; there is no
   per-request refresh mint step. `MetaError(code=190)` → ReauthRequired.
 - The Custom Audience Users API returns `{"audience_id": "..."}` on success;
   we surface that as the `google_request_id` field on the job (same column
   used for both providers to keep the audit-log renderer uniform).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

from pymongo import ReturnDocument

from ..security.token_vault import TokenVault, VaultAuthenticationError
from .datamanager import (
    MetaError,
    ReauthRequired,
    TenantMetaConfig,
    add_or_remove_users,
)
from ..google_ads.normalize import normalize_batch    # shared normalization
from .oauth import revoke_access_token

logger = logging.getLogger("erp.integrations.meta_ads.worker")

PROVIDER = "meta_ads"

# ---- Tunables (env-overridable, sane defaults) --------------------
FLUSH_MAX_AGE_SECONDS = int(os.environ.get("META_FLUSH_MAX_AGE_S", "600"))
FLUSH_MAX_MEMBERS    = int(os.environ.get("META_FLUSH_MAX_MEMBERS", "2000"))
WORKER_LOOP_INTERVAL_SECONDS = int(os.environ.get("META_WORKER_INTERVAL_S", "15"))
MAX_ATTEMPTS = 6


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def _idempotency_key(tenant_id: str, op: str, audience_id: str, student_ids: list[str]) -> str:
    bucket = int(time.time() // 600)
    src = "|".join([
        tenant_id, PROVIDER, op, audience_id or "",
        ",".join(sorted(student_ids)),
        str(bucket),
    ])
    return hashlib.sha256(src.encode("utf-8")).hexdigest()


# ==================================================================
# FLUSHER — sync_buffer(provider=meta_ads) → audience_sync_jobs
# ==================================================================

async def flush_buffers(db) -> int:
    cutoff = _now() - timedelta(seconds=FLUSH_MAX_AGE_SECONDS)
    ready = db.sync_buffer.find({
        "provider": PROVIDER,
        "$or": [
            {"created_at": {"$lte": cutoff.isoformat()}},
            {"$expr": {"$gte": [{"$size": {"$ifNull": ["$student_ids", []]}}, FLUSH_MAX_MEMBERS]}},
        ],
    })
    created = 0
    async for buf in ready:
        try:
            if await _flush_one(db, buf):
                created += 1
        except Exception:
            logger.exception("meta flush_one failed for buffer=%s", buf.get("_id"))
    return created


async def _flush_one(db, buf: dict) -> bool:
    claimed = await db.sync_buffer.find_one_and_delete({"_id": buf["_id"]})
    if not claimed:
        return False

    tenant_id = claimed["tenant_id"]
    op = claimed["op"]
    student_ids = claimed.get("student_ids") or []
    trigger = claimed.get("trigger") or "segment_transition"
    pre_hashed = claimed.get("pre_hashed_identifiers") or []

    if not student_ids and not pre_hashed:
        return False

    tenant = await db.tenants.find_one(
        {"id": tenant_id}, {"_id": 0, "integrations.meta_ads": 1},
    )
    ma = ((tenant or {}).get("integrations") or {}).get("meta_ads") or {}
    audience_id = ma.get("custom_audience_id") or ""

    job_id = str(uuid4())
    idem = _idempotency_key(tenant_id, op, audience_id, student_ids)

    doc = {
        "id": job_id,
        "tenant_id": tenant_id,
        "provider": PROVIDER,
        "op": op,
        "trigger": trigger,
        "student_ids": student_ids,
        "pre_hashed_identifiers": pre_hashed,
        "identifier_count": 0,
        "quarantined_student_ids": [],
        "idempotency_key": idem,
        "status": "queued",
        "attempts": 0,
        "next_attempt_at": _now_iso(),
        "last_error": None,
        "google_request_id": None,      # reused for Meta trace id
        "created_at": _now_iso(),
        "started_at": None,
        "completed_at": None,
    }
    try:
        await db.audience_sync_jobs.insert_one(doc)
        logger.info(
            "meta flushed buffer → job id=%s tenant=%s op=%s size=%d",
            job_id, tenant_id, op, len(student_ids),
        )
        return True
    except Exception as exc:
        if "duplicate key" in str(exc).lower():
            logger.info(
                "meta dedupe blocked duplicate job (idempotency_key match) tenant=%s op=%s",
                tenant_id, op,
            )
            return False
        raise


# ==================================================================
# WORKER TICK — one job per call
# ==================================================================

async def worker_tick(db, vault: Optional[TokenVault] = None) -> Optional[str]:
    vault = vault or TokenVault.from_env()

    now_iso = _now_iso()
    claimed = await db.audience_sync_jobs.find_one_and_update(
        {"status": "queued", "provider": PROVIDER, "next_attempt_at": {"$lte": now_iso}},
        {"$set": {"status": "running", "started_at": now_iso}, "$inc": {"attempts": 1}},
        sort=[("next_attempt_at", 1)],
        return_document=ReturnDocument.AFTER,
    )
    if not claimed:
        return None

    job_id = claimed["id"]
    tenant_id = claimed["tenant_id"]

    try:
        await _execute_job(db, claimed, vault)
    except ReauthRequired:
        await _mark_reauth(db, job_id, tenant_id)
    except MetaError as exc:
        await _apply_retry_policy(db, claimed, exc)
    except VaultAuthenticationError:
        logger.error(
            "Vault auth failed for meta job=%s tenant=%s — dead-lettering",
            job_id, tenant_id,
        )
        await _dead_letter(db, job_id, {
            "code": "INTERNAL_VAULT_ERROR",
            "retry_class": "AUTH_TERMINAL",
            "message_safe": "Credential decryption failed. Reconnect Meta Ads.",
        })
    except Exception:
        logger.exception("meta worker_tick unexpected error job=%s", job_id)
        await _apply_retry_policy(db, claimed, MetaError(
            "unexpected exception",
            retry_class="RETRY_SHORT",
            code="INTERNAL_ERROR",
            message_safe="Internal error. Will retry.",
        ))
    return job_id


async def _execute_job(db, job: dict, vault: TokenVault) -> None:
    tenant_id = job["tenant_id"]
    job_id = job["id"]
    op = job["op"]
    student_ids = job.get("student_ids") or []

    tenant = await db.tenants.find_one(
        {"id": tenant_id}, {"_id": 0, "integrations.meta_ads": 1},
    )
    ma = ((tenant or {}).get("integrations") or {}).get("meta_ads") or {}
    if ma.get("connection_status") != "connected":
        await _dead_letter(db, job_id, {
            "code": "TENANT_NOT_CONNECTED",
            "retry_class": "CONFIG_TERMINAL",
            "message_safe": "Meta Ads is no longer connected for this workspace.",
        })
        return

    cfg = TenantMetaConfig(
        tenant_id=tenant_id,
        ad_account_id=ma.get("ad_account_id") or "",
        custom_audience_id=ma.get("custom_audience_id") or "",
        business_id=ma.get("business_id"),
        tos_confirmed=bool(ma.get("tos_confirmed")),
    )

    cred = await db.integration_credentials.find_one(
        {"tenant_id": tenant_id, "provider": PROVIDER},
    )
    if not cred:
        await _mark_reauth(db, job_id, tenant_id)
        return
    access_token = vault.decrypt(cred, tenant_id=tenant_id, provider=PROVIDER)

    pre_hashed = job.get("pre_hashed_identifiers") or []
    quarantined: list = []
    if pre_hashed:
        from ..google_ads.normalize import HashedIdentifier
        identifiers = [
            (
                entry.get("student_id") or "purged",
                HashedIdentifier(
                    email_sha256=entry.get("email_sha256"),
                    phone_sha256=entry.get("phone_sha256"),
                ),
            )
            for entry in pre_hashed
            if entry.get("email_sha256") or entry.get("phone_sha256")
        ]
    else:
        students = await db.students.find(
            {"tenant_id": tenant_id, "id": {"$in": student_ids}},
            {"_id": 0, "id": 1, "email": 1, "phone": 1, "marketing_consent": 1, "is_minor": 1},
        ).to_list(length=len(student_ids))
        identifiers, quarantined = normalize_batch(students, op=op)

    if not identifiers:
        await db.audience_sync_jobs.update_one(
            {"id": job_id},
            {"$set": {
                "status": "succeeded",
                "quarantined_student_ids": quarantined,
                "identifier_count": 0,
                "completed_at": _now_iso(),
                "last_error": None,
            }},
        )
        logger.info(
            "meta job=%s tenant=%s: nothing to send (quarantined=%d, total=%d)",
            job_id, tenant_id, len(quarantined), len(student_ids),
        )
        return

    result = await add_or_remove_users(op, access_token, cfg, identifiers)

    now = _now_iso()
    await db.audience_sync_jobs.update_one(
        {"id": job_id},
        {"$set": {
            "status": "succeeded",
            "identifier_count": result.accepted_count,
            "quarantined_student_ids": quarantined,
            "google_request_id": result.request_id,
            "completed_at": now,
            "last_error": None,
        }},
    )
    sent_student_ids = list({sid for sid, _ in identifiers})
    await db.students.update_many(
        {"tenant_id": tenant_id, "id": {"$in": sent_student_ids}},
        {"$set": {
            "ads_sync.meta.member": op == "add",
            "ads_sync.meta.last_synced_at": now,
        }},
    )
    await db.tenants.update_one(
        {"id": tenant_id},
        {"$set": {
            "integrations.meta_ads.last_sync_at": now,
            "integrations.meta_ads.last_error": None,
        }},
    )
    logger.info(
        "meta job=%s tenant=%s op=%s accepted=%d",
        job_id, tenant_id, op, result.accepted_count,
    )


# ---- Retry / terminal state helpers -------------------------------

async def _apply_retry_policy(db, job: dict, exc: MetaError) -> None:
    job_id = job["id"]
    attempts = job.get("attempts", 1)
    cls = exc.retry_class
    safe = exc.safe_record()

    if cls in ("CONFIG_TERMINAL", "DATA_TERMINAL"):
        await _dead_letter(db, job_id, safe)
        return
    if cls == "AUTH_TERMINAL":
        await _mark_reauth(db, job_id, job["tenant_id"], safe)
        return
    if attempts >= MAX_ATTEMPTS:
        await _dead_letter(db, job_id, safe)
        return

    if cls == "RETRY_ONCE":
        delay = 30
    elif cls == "RETRY_SHORT":
        delay = min(60 * (2 ** attempts), 15 * 60)
    elif cls == "RETRY_LONG":
        delay = [15 * 60, 60 * 60, 120 * 60][min(attempts - 1, 2)]
    else:
        delay = 60

    if exc.retry_after:
        delay = max(delay, int(exc.retry_after))

    next_iso = (_now() + timedelta(seconds=delay)).isoformat()
    await db.audience_sync_jobs.update_one(
        {"id": job_id},
        {"$set": {
            "status": "failed_retryable",
            "next_attempt_at": next_iso,
            "last_error": safe,
        }},
    )
    await db.audience_sync_jobs.update_one(
        {"id": job_id, "status": "failed_retryable"},
        {"$set": {"status": "queued"}},
    )
    logger.info("meta job=%s scheduled retry in %ds (class=%s attempts=%d)", job_id, delay, cls, attempts)


async def _dead_letter(db, job_id: str, safe: dict) -> None:
    await db.audience_sync_jobs.update_one(
        {"id": job_id},
        {"$set": {
            "status": "dead_letter",
            "last_error": safe,
            "completed_at": _now_iso(),
        }},
    )
    logger.warning("meta job=%s dead-lettered (code=%s)", job_id, safe.get("code"))


async def _mark_reauth(db, job_id: str, tenant_id: str, safe: Optional[dict] = None) -> None:
    safe = safe or {
        "code": "META_TOKEN_EXPIRED",
        "retry_class": "AUTH_TERMINAL",
        "message_safe": "Meta access has expired or was revoked. Reconnect Meta Ads.",
    }
    await db.audience_sync_jobs.update_one(
        {"id": job_id},
        {"$set": {
            "status": "skipped_reauth",
            "last_error": safe,
            "completed_at": _now_iso(),
        }},
    )
    cred = await db.integration_credentials.find_one(
        {"tenant_id": tenant_id, "provider": PROVIDER},
    )
    if cred:
        try:
            vault = TokenVault.from_env()
            at = vault.decrypt(cred, tenant_id=tenant_id, provider=PROVIDER)
            await revoke_access_token(at)
        except Exception:
            logger.info(
                "meta reauth: could not decrypt/revoke old token for tenant=%s (already invalid)",
                tenant_id,
            )
    await db.integration_credentials.delete_one(
        {"tenant_id": tenant_id, "provider": PROVIDER},
    )
    await db.tenants.update_one(
        {"id": tenant_id},
        {"$set": {
            "integrations.meta_ads.connection_status": "reauth_required",
            "integrations.meta_ads.connected": False,
            "integrations.meta_ads.last_error": {
                "code": safe["code"],
                "message_safe": safe["message_safe"],
                "at": _now_iso(),
            },
        }},
    )
    logger.warning("meta tenant=%s flipped to reauth_required", tenant_id)


# ==================================================================
# BACKGROUND LOOP
# ==================================================================

_worker_task: Optional[asyncio.Task] = None


def start_worker(db) -> None:
    global _worker_task
    if _worker_task and not _worker_task.done():
        return
    _worker_task = asyncio.create_task(_background_loop(db), name="meta_ads_worker")


async def _background_loop(db) -> None:
    logger.info(
        "meta_ads worker background loop starting (interval=%ds)",
        WORKER_LOOP_INTERVAL_SECONDS,
    )
    while True:
        try:
            await flush_buffers(db)
            for _ in range(5):
                claimed = await worker_tick(db)
                if not claimed:
                    break
        except asyncio.CancelledError:
            logger.info("meta_ads worker cancelled — shutting down")
            raise
        except Exception:
            logger.exception("meta background_loop iteration failed (continuing)")
        await asyncio.sleep(WORKER_LOOP_INTERVAL_SECONDS)
