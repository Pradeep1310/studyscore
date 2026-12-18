"""Async background worker — buffer flusher + Data Manager delivery.

Runtime model (single-process for now, per §12.1 acceptable at launch):

    background_loop() runs forever, alternating:
        1. flush_buffers()  — turns `sync_buffer` rows into `audience_sync_jobs`
        2. worker_tick()    — claims one queued job, calls Google, updates state

Retry policy (§11.1):
    RETRY_ONCE   → 30s next_attempt_at, no cap
    RETRY_SHORT  → 2^attempts minutes, capped at 15 min, 6 attempts
    RETRY_LONG   → 15/60/120 min, then dead_letter
    AUTH_TERMINAL → skipped_reauth + tenant flipped to reauth_required
    CONFIG_TERMINAL / DATA_TERMINAL → dead_letter (no auto-retry)

Concurrency: at MOST one worker_tick can hold a given job at any time —
`find_one_and_update(status: queued → running)` is atomic in MongoDB.
Safe to run multiple worker processes as long as the mongo primary is
the arbiter.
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
    DataManagerError,
    ReauthRequired,
    TenantAdsConfig,
    ingest_or_remove,
    mint_access_token,
)
from .normalize import normalize_batch
from .oauth import revoke_refresh_token

logger = logging.getLogger("erp.integrations.google_ads.worker")

PROVIDER = "google_ads"

# ---- Tunables ------------------------------------------------------

FLUSH_MAX_AGE_SECONDS = int(os.environ.get("GOOGLE_FLUSH_MAX_AGE_S", "600"))   # 10 min
FLUSH_MAX_MEMBERS    = int(os.environ.get("GOOGLE_FLUSH_MAX_MEMBERS", "2000"))
WORKER_LOOP_INTERVAL_SECONDS = int(os.environ.get("GOOGLE_WORKER_INTERVAL_S", "10"))
MAX_ATTEMPTS = 6


# ---- Helpers -------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def _idempotency_key(tenant_id: str, op: str, user_list_id: str, student_ids: list[str]) -> str:
    """Deterministic dedupe key. If the same batch is flushed twice within
    the same 10-min bucket, the unique index blocks a duplicate job.
    """
    bucket = int(time.time() // 600)
    src = "|".join([
        tenant_id, PROVIDER, op, user_list_id or "",
        ",".join(sorted(student_ids)),
        str(bucket),
    ])
    return hashlib.sha256(src.encode("utf-8")).hexdigest()


# ==================================================================
# FLUSHER — sync_buffer → audience_sync_jobs
# ==================================================================

async def flush_buffers(db) -> int:
    """Promote buffer rows into jobs when >=10 min old OR >=2000 members.

    Returns the number of jobs created (0..N).
    """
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
        except Exception:  # noqa: BLE001
            logger.exception("flush_one failed for buffer=%s", buf.get("_id"))
    return created


async def _flush_one(db, buf: dict) -> bool:
    """Atomically claim + delete a buffer row and enqueue a job.

    Deletion is the claim: a second worker seeing the same row will not
    find it after `find_one_and_delete`.
    """
    claimed = await db.sync_buffer.find_one_and_delete({"_id": buf["_id"]})
    if not claimed:
        return False

    tenant_id = claimed["tenant_id"]
    op = claimed["op"]
    student_ids = claimed.get("student_ids") or []
    trigger = claimed.get("trigger") or "segment_transition"
    # Pre-computed hashes for records that have been (or are about to be)
    # hard-deleted from `students` — e.g. GDPR/DPDP purge (§Enterprise).
    # When present, worker uses these directly instead of loading students.
    pre_hashed = claimed.get("pre_hashed_identifiers") or []

    if not student_ids and not pre_hashed:
        return False

    # Look up the tenant's config once to embed the list_id in the idempotency key
    tenant = await db.tenants.find_one(
        {"id": tenant_id}, {"_id": 0, "integrations.google_ads": 1},
    )
    ga = ((tenant or {}).get("integrations") or {}).get("google_ads") or {}
    user_list_id = ga.get("user_list_id") or ""

    job_id = str(uuid4())
    idem = _idempotency_key(tenant_id, op, user_list_id, student_ids)

    doc = {
        "id": job_id,
        "tenant_id": tenant_id,
        "provider": PROVIDER,
        "op": op,
        "trigger": trigger,
        "student_ids": student_ids,
        "pre_hashed_identifiers": pre_hashed,
        "identifier_count": 0,   # populated at run time after normalization
        "quarantined_student_ids": [],
        "idempotency_key": idem,
        "status": "queued",
        "attempts": 0,
        "next_attempt_at": _now_iso(),
        "last_error": None,
        "google_request_id": None,
        "created_at": _now_iso(),
        "started_at": None,
        "completed_at": None,
    }
    try:
        await db.audience_sync_jobs.insert_one(doc)
        logger.info("flushed buffer → job id=%s tenant=%s op=%s size=%d", job_id, tenant_id, op, len(student_ids))
        return True
    except Exception as exc:  # noqa: BLE001
        if "duplicate key" in str(exc).lower():
            logger.info("dedupe blocked duplicate job (idempotency_key match) tenant=%s op=%s", tenant_id, op)
            return False
        raise


# ==================================================================
# WORKER TICK — one job per call
# ==================================================================

async def worker_tick(db, vault: Optional[TokenVault] = None) -> Optional[str]:
    """Claim one runnable job, execute it against Google, update state.

    Returns the job id it processed, or None if nothing was runnable.

    The tick is deliberately atomic and single-purpose so multiple ticks
    can safely run in parallel workers.
    """
    vault = vault or TokenVault.from_env()

    # Atomic claim: status queued → running, only if next_attempt_at is due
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
    except DataManagerError as exc:
        await _apply_retry_policy(db, claimed, exc)
    except VaultAuthenticationError:
        # Credential corruption — this is a hard security signal
        logger.error("Vault auth failed for job=%s tenant=%s — dead-lettering", job_id, tenant_id)
        await _dead_letter(db, job_id, {
            "code": "INTERNAL_VAULT_ERROR",
            "retry_class": "AUTH_TERMINAL",
            "message_safe": "Credential decryption failed. Reconnect Google Ads.",
        })
    except Exception:  # noqa: BLE001
        logger.exception("worker_tick unexpected error job=%s", job_id)
        await _apply_retry_policy(db, claimed, DataManagerError(
            "unexpected exception",
            retry_class="RETRY_SHORT",
            code="INTERNAL_ERROR",
            message_safe="Internal error. Will retry.",
        ))
    return job_id


async def _execute_job(db, job: dict, vault: TokenVault) -> None:
    """Full happy path for one claimed job."""
    tenant_id = job["tenant_id"]
    job_id = job["id"]
    op = job["op"]
    student_ids = job.get("student_ids") or []

    # 1. Load tenant config + credential
    tenant = await db.tenants.find_one({"id": tenant_id}, {"_id": 0, "integrations.google_ads": 1})
    ga = ((tenant or {}).get("integrations") or {}).get("google_ads") or {}
    if ga.get("connection_status") != "connected":
        await _dead_letter(db, job_id, {
            "code": "TENANT_NOT_CONNECTED",
            "retry_class": "CONFIG_TERMINAL",
            "message_safe": "Google Ads is no longer connected for this workspace.",
        })
        return

    cfg = TenantAdsConfig(
        tenant_id=tenant_id,
        google_customer_id=ga["google_customer_id"],
        login_account_id=ga.get("login_account_id"),
        user_list_id=ga["user_list_id"],
        tos_confirmed=bool(ga.get("tos_confirmed")),
    )

    cred = await db.integration_credentials.find_one({"tenant_id": tenant_id, "provider": PROVIDER})
    if not cred:
        await _mark_reauth(db, job_id, tenant_id)
        return
    refresh_token = vault.decrypt(cred, tenant_id=tenant_id, provider=PROVIDER)

    # 2. Build the identifier list. Two paths:
    #    a) Normal jobs → load students from Mongo and normalize.
    #    b) Purge jobs  → student was hard-deleted; use `pre_hashed_identifiers`
    #       that the purge endpoint snapshot before deleting the record.
    pre_hashed = job.get("pre_hashed_identifiers") or []
    quarantined: list = []
    if pre_hashed:
        from .normalize import HashedIdentifier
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

    # 3. If nothing survived normalization, close the job as succeeded-with-quarantine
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
            "job=%s tenant=%s: nothing to send (quarantined=%d, total=%d)",
            job_id, tenant_id, len(quarantined), len(student_ids),
        )
        return

    # 4. Mint token + POST
    access = await mint_access_token(refresh_token, tenant_id)
    result = await ingest_or_remove(op, access, cfg, identifiers, validate_only=False)

    # 5. Update job + per-student membership flag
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
            "ads_sync.google.member": op == "add",
            "ads_sync.google.last_synced_at": now,
        }},
    )
    await db.tenants.update_one(
        {"id": tenant_id},
        {"$set": {"integrations.google_ads.last_sync_at": now, "integrations.google_ads.last_error": None}},
    )
    logger.info(
        "job=%s tenant=%s op=%s accepted=%d request_id=%s",
        job_id, tenant_id, op, result.accepted_count, result.request_id,
    )


# ---- Retry / terminal state helpers -------------------------------

async def _apply_retry_policy(db, job: dict, exc: DataManagerError) -> None:
    """Decide next_attempt_at from the retry class + attempts count."""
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
        delay = min(60 * (2 ** attempts), 15 * 60)   # 2,4,8,16→cap 15min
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
    # Re-queue for another tick
    await db.audience_sync_jobs.update_one(
        {"id": job_id, "status": "failed_retryable"},
        {"$set": {"status": "queued"}},
    )
    logger.info("job=%s scheduled retry in %ds (class=%s attempts=%d)", job_id, delay, cls, attempts)


async def _dead_letter(db, job_id: str, safe: dict) -> None:
    await db.audience_sync_jobs.update_one(
        {"id": job_id},
        {"$set": {
            "status": "dead_letter",
            "last_error": safe,
            "completed_at": _now_iso(),
        }},
    )
    logger.warning("job=%s dead-lettered (code=%s)", job_id, safe.get("code"))


async def _mark_reauth(db, job_id: str, tenant_id: str, safe: Optional[dict] = None) -> None:
    """Full reauth protocol per §5.5 / §11.2:
        1. Mark the job skipped_reauth (§11.2 line 3)
        2. Attempt to revoke the (already-invalid) refresh token at Google (best effort)
        3. Delete the credential locally
        4. Flip tenant.integrations.google_ads.connection_status → reauth_required
    """
    safe = safe or {
        "code": "GOOGLE_INVALID_GRANT",
        "retry_class": "AUTH_TERMINAL",
        "message_safe": "Google access has expired or was revoked. Reconnect Google Ads.",
    }
    await db.audience_sync_jobs.update_one(
        {"id": job_id},
        {"$set": {
            "status": "skipped_reauth",
            "last_error": safe,
            "completed_at": _now_iso(),
        }},
    )
    # Try to revoke the now-broken refresh token — best-effort.
    cred = await db.integration_credentials.find_one({"tenant_id": tenant_id, "provider": PROVIDER})
    if cred:
        try:
            vault = TokenVault.from_env()
            rt = vault.decrypt(cred, tenant_id=tenant_id, provider=PROVIDER)
            await revoke_refresh_token(rt)
        except Exception:  # noqa: BLE001
            logger.info("reauth: could not decrypt/revoke old token for tenant=%s (already invalid)", tenant_id)
    await db.integration_credentials.delete_one({"tenant_id": tenant_id, "provider": PROVIDER})
    await db.tenants.update_one(
        {"id": tenant_id},
        {"$set": {
            "integrations.google_ads.connection_status": "reauth_required",
            "integrations.google_ads.connected": False,
            "integrations.google_ads.last_error": {
                "code": safe["code"],
                "message_safe": safe["message_safe"],
                "at": _now_iso(),
            },
        }},
    )
    logger.warning("tenant=%s flipped to reauth_required", tenant_id)


# ==================================================================
# BACKGROUND LOOP — flushes + ticks forever
# ==================================================================

_worker_task: Optional[asyncio.Task] = None


def start_worker(db) -> None:
    """Start the background loop as an asyncio task. Idempotent."""
    global _worker_task
    if _worker_task and not _worker_task.done():
        return
    _worker_task = asyncio.create_task(_background_loop(db), name="google_ads_worker")


async def _background_loop(db) -> None:
    """Runs forever. Alternates flush + tick with a short sleep. Also
    kicks off nightly reconciliation once per 24h per tenant."""
    from .reconciliation import reconciliation_tick

    logger.info("google_ads worker background loop starting (interval=%ds)", WORKER_LOOP_INTERVAL_SECONDS)
    tick_count = 0
    while True:
        try:
            await flush_buffers(db)
            # Drain up to 5 jobs per interval so a queued backlog doesn't rot
            for _ in range(5):
                claimed = await worker_tick(db)
                if not claimed:
                    break

            # Reconciliation runs at most every ~15 min (90 ticks × 10s) — it
            # skips itself internally when tenants have been reconciled within 24h.
            tick_count += 1
            if tick_count % 90 == 0:
                try:
                    result = await reconciliation_tick(db)
                    if result.get("ran"):
                        logger.info("reconciliation tick: %s", result)
                except Exception:  # noqa: BLE001
                    logger.exception("reconciliation_tick failed (continuing)")
        except asyncio.CancelledError:
            logger.info("google_ads worker cancelled — shutting down")
            raise
        except Exception:  # noqa: BLE001
            logger.exception("background_loop iteration failed (continuing)")
        await asyncio.sleep(WORKER_LOOP_INTERVAL_SECONDS)
