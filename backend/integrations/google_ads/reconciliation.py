"""Nightly reconciliation — heal missed segment-transition events.

Spec §8.5. The trigger-based sync is at-most-once at the source (a Mongo
write to `students` that misses due to a process crash, deploy race, or
downstream MongoDB primary election leaves the student's `segment` correct
but the `ads_sync.google.member` flag stale).

Reconciliation is the safety net:
    1. Read every dormant student (segment ∈ {cold, lost}) whose
       ads_sync.google.member is NOT true → buffer an "add" for them.
    2. Read every student whose ads_sync.google.member IS true but whose
       segment is no longer dormant → buffer a "remove".
    3. Skip tenants that are not currently `connected`.

Runs at most once per tenant per 24 hours. State is persisted on the
tenant sub-doc (`integrations.google_ads.last_reconciled_at`) so a
restart resumes cleanly.

This module ONLY buffers rows — the existing worker.py flusher + tick
picks the batches up and delivers them, so we get the same normalization,
consent gating, retry taxonomy, log redaction, and audit trail for free.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

from .triggers import DORMANT_SEGMENTS, _buffer  # re-use provider-agnostic buffer writer

logger = logging.getLogger("erp.integrations.google_ads.reconciliation")

PROVIDER = "google_ads"
RECONCILE_INTERVAL_HOURS = 24
BATCH_LIMIT = 2000   # match the worker's flush threshold to avoid one super-batch


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def reconcile_tenant(db, tenant_id: str, triggered_by: str = "scheduled") -> dict:
    """Run one reconciliation pass for a tenant. Returns a summary dict.

    Idempotent — the buffer is per-(tenant, provider, op) and dedupes IDs
    via $addToSet, so calling this twice in the same window is safe.

    `triggered_by` is persisted on the `reconciliation_runs` audit row.
        - "scheduled"  — invoked by the nightly background loop (§8.5)
        - "manual"     — invoked by the tenant admin via the Report Card UI
    """
    run_id = str(uuid4())
    started_at = _now()

    tenant = await db.tenants.find_one(
        {"id": tenant_id},
        {"_id": 0, "integrations.google_ads": 1},
    )
    if not tenant:
        return {"skipped": "tenant_not_found"}
    ga = (tenant.get("integrations") or {}).get("google_ads") or {}
    if ga.get("connection_status") != "connected":
        return {"skipped": "not_connected"}

    summary = {
        "run_id": run_id, "tenant_id": tenant_id,
        "buffered_add": 0, "buffered_remove": 0, "in_sync": 0,
    }
    status = "success"
    error_note: Optional[str] = None

    try:
        # ---- PASS 1: dormant but not marked as member → buffer add
        cursor = db.students.find(
            {
                "tenant_id": tenant_id,
                "segment": {"$in": list(DORMANT_SEGMENTS)},
                "marketing_consent.granted": True,
                "$or": [
                    {"ads_sync.google.member": {"$exists": False}},
                    {"ads_sync.google.member": False},
                ],
            },
            {"_id": 0, "id": 1},
        )
        async for stu in cursor:
            await _buffer(db, tenant_id, "add", stu["id"], trigger="reconciliation")
            summary["buffered_add"] += 1
            if summary["buffered_add"] >= BATCH_LIMIT:
                break

        # ---- PASS 2: member=true but segment no longer dormant → buffer remove
        cursor = db.students.find(
            {
                "tenant_id": tenant_id,
                "segment": {"$nin": list(DORMANT_SEGMENTS)},
                "ads_sync.google.member": True,
            },
            {"_id": 0, "id": 1},
        )
        async for stu in cursor:
            await _buffer(db, tenant_id, "remove", stu["id"], trigger="reconciliation")
            summary["buffered_remove"] += 1
            if summary["buffered_remove"] >= BATCH_LIMIT:
                break
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        error_note = str(exc)[:240]
        logger.exception("reconcile_tenant failed tenant=%s", tenant_id)

    finished_at = _now()

    # Persist last-run timestamp so the scheduler can skip us for 24h
    await db.tenants.update_one(
        {"id": tenant_id},
        {"$set": {"integrations.google_ads.last_reconciled_at": finished_at.isoformat()}},
    )

    # Durable audit row — this is what the Report Card reads.
    await db.reconciliation_runs.insert_one({
        "id": run_id,
        "tenant_id": tenant_id,
        "provider": PROVIDER,
        "triggered_by": triggered_by,
        "ran_at": started_at.isoformat(),
        "completed_at": finished_at.isoformat(),
        "duration_ms": int((finished_at - started_at).total_seconds() * 1000),
        "status": status,
        "add_buffered_count": summary["buffered_add"],
        "remove_buffered_count": summary["buffered_remove"],
        "error_note": error_note,
    })

    logger.info(
        "reconciliation tenant=%s trigger=%s +add=%d +remove=%d status=%s",
        tenant_id, triggered_by, summary["buffered_add"], summary["buffered_remove"], status,
    )
    summary["status"] = status
    return summary


async def _tenants_due(db) -> list[str]:
    """List connected tenants whose last_reconciled_at is >24h ago (or never)."""
    cutoff = (_now() - timedelta(hours=RECONCILE_INTERVAL_HOURS)).isoformat()
    ids: list[str] = []
    cursor = db.tenants.find(
        {
            "integrations.google_ads.connection_status": "connected",
            "$or": [
                {"integrations.google_ads.last_reconciled_at": {"$exists": False}},
                {"integrations.google_ads.last_reconciled_at": {"$lte": cutoff}},
            ],
        },
        {"_id": 0, "id": 1},
    )
    async for t in cursor:
        ids.append(t["id"])
    return ids


async def reconciliation_tick(db) -> dict:
    """One pass across all due tenants. Called from the worker's background loop.

    Returns a summary of what was processed this tick (empty when nothing is due).
    """
    due = await _tenants_due(db)
    if not due:
        return {"ran": 0}

    per_tenant = []
    for tid in due:
        try:
            per_tenant.append(await reconcile_tenant(db, tid, triggered_by="scheduled"))
        except Exception:  # noqa: BLE001
            logger.exception("reconciliation failed for tenant=%s", tid)
    return {"ran": len(per_tenant), "tenants": per_tenant}
