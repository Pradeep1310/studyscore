"""Segment-change hooks that feed the buffered sync pipeline.

The rest of the app calls a single function — `on_student_segment_change`
— whenever a student's `segment` field moves. That function decides
whether an add or remove should be buffered, then writes to the
`sync_buffer` collection.

Rules (spec §8.1):

    new ∈ {cold, lost}  AND  old ∉ {cold, lost}   → buffer "add"
    old ∈ {cold, lost}  AND  new ∉ {cold, lost}   → buffer "remove"
    marketing_consent withdrawn while member==true → buffer immediate "remove"
                                                     (trigger = consent_withdrawal)

    Anything else       → no-op

We keep the trigger contract as thin as possible: no LLM calls, no HTTP,
no schedules. The flusher (worker.py) turns buffered rows into jobs.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Literal, Optional

logger = logging.getLogger("erp.integrations.google_ads.triggers")

DORMANT_SEGMENTS = {"cold", "lost"}
Op = Literal["add", "remove"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _tenant_is_connected(db, tenant_id: str) -> bool:
    """Cheap gate. If the tenant hasn't connected Google Ads (or is in
    reauth/error), skip buffering entirely.
    """
    t = await db.tenants.find_one(
        {"id": tenant_id},
        {"_id": 0, "integrations.google_ads.connection_status": 1},
    )
    if not t:
        return False
    ga = (t.get("integrations") or {}).get("google_ads") or {}
    return ga.get("connection_status") == "connected"


async def _connected_providers(db, tenant_id: str) -> list[str]:
    """Return the list of ads providers this tenant currently has in a
    'connected' state (subset of {'google_ads', 'meta_ads'})."""
    t = await db.tenants.find_one(
        {"id": tenant_id},
        {"_id": 0,
         "integrations.google_ads.connection_status": 1,
         "integrations.meta_ads.connection_status": 1},
    )
    if not t:
        return []
    ints = t.get("integrations") or {}
    out: list[str] = []
    if (ints.get("google_ads") or {}).get("connection_status") == "connected":
        out.append("google_ads")
    if (ints.get("meta_ads") or {}).get("connection_status") == "connected":
        out.append("meta_ads")
    return out


async def _buffer(db, tenant_id: str, op: Op, student_id: str, trigger: str, provider: str = "google_ads") -> None:
    """Upsert one row into the tenant's `sync_buffer` (§8.2).

    Structure: one buffer doc per (tenant_id, provider, op). Student IDs
    accumulate in a set-like array to prevent duplicate members.
    """
    await db.sync_buffer.update_one(
        {"tenant_id": tenant_id, "provider": provider, "op": op},
        {
            "$setOnInsert": {
                "tenant_id": tenant_id,
                "provider": provider,
                "op": op,
                "created_at": _now_iso(),
                "trigger": trigger,
            },
            "$addToSet": {"student_ids": student_id},
            "$set": {"updated_at": _now_iso()},
        },
        upsert=True,
    )


async def on_student_segment_change(
    db,
    student: dict,
    old_segment: Optional[str],
    new_segment: Optional[str],
) -> None:
    """Called by server.py after any operation that changes `students.segment`.

    Buffers to EVERY connected ads provider (Google + Meta). Best-effort:
    swallows exceptions. Reconciliation heals any misses.
    """
    try:
        if old_segment == new_segment:
            return
        tenant_id = student.get("tenant_id")
        if not tenant_id:
            return
        providers = await _connected_providers(db, tenant_id)
        if not providers:
            return

        entered = new_segment in DORMANT_SEGMENTS and old_segment not in DORMANT_SEGMENTS
        left = old_segment in DORMANT_SEGMENTS and new_segment not in DORMANT_SEGMENTS
        if not (entered or left):
            return

        op: Op = "add" if entered else "remove"
        for provider in providers:
            await _buffer(db, tenant_id, op, student["id"], trigger="segment_transition", provider=provider)
        logger.info(
            "sync_buffer +%s student=%s tenant=%s providers=%s (%s→%s)",
            op, student["id"], tenant_id, providers, old_segment, new_segment,
        )
    except Exception:  # noqa: BLE001
        # Never let the trigger break a mutating request.
        logger.exception("segment-change trigger failed (non-fatal)")


async def on_consent_withdrawal(db, student: dict) -> None:
    """Called when a student revokes marketing consent.

    Immediately buffers a `remove` if the student is currently a member on
    any connected ads provider.
    """
    try:
        tenant_id = student.get("tenant_id")
        if not tenant_id:
            return
        providers = await _connected_providers(db, tenant_id)
        if not providers:
            return

        ads = (student.get("ads_sync") or {})
        for provider in providers:
            key = "google" if provider == "google_ads" else "meta"
            currently_member = (ads.get(key) or {}).get("member", False)
            if currently_member:
                await _buffer(db, tenant_id, "remove", student["id"],
                              trigger="consent_withdrawal", provider=provider)
                logger.info(
                    "sync_buffer +remove (consent withdrawal) student=%s tenant=%s provider=%s",
                    student["id"], tenant_id, provider,
                )
    except Exception:  # noqa: BLE001
        logger.exception("consent-withdrawal trigger failed (non-fatal)")
