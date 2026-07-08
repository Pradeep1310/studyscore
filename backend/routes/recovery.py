"""Recovery queue, batch score, sync-backlog to ads providers."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from core.db import db
from core.logger import logger
from core.security import get_current_user, require_roles
from core.tenancy import log_activity, now_iso, tenant_filter, student_query_filter
from services.ai import compute_recovery_score


router = APIRouter(tags=["recovery"])


ADS_PROVIDERS = ["google_ads", "meta_ads"]   # provider-agnostic buffer targets


@router.get("/recovery/queue")
async def recovery_queue(user: dict = Depends(get_current_user)):
    """Cold/Lost students grouped by dormancy buckets: 30d / 60d / 90d+."""
    base = student_query_filter(user)
    base["segment"] = {"$in": ["cold", "lost"]}
    students = await db.students.find(base, {"_id": 0}).to_list(500)
    now = datetime.now(timezone.utc)
    buckets = {"30d": [], "60d": [], "90d_plus": []}
    for s in students:
        lc = s.get("last_contact_at")
        if not lc:
            buckets["90d_plus"].append(s)
            continue
        try:
            d = datetime.fromisoformat(lc.replace("Z", "+00:00"))
            days = (now - d).days
        except Exception:
            days = 999
        s["stale_days"] = days
        if days >= 90:
            buckets["90d_plus"].append(s)
        elif days >= 60:
            buckets["60d"].append(s)
        elif days >= 30:
            buckets["30d"].append(s)
    for k in buckets:
        buckets[k].sort(key=lambda x: x.get("stale_days", 0), reverse=True)
    return {
        "total": sum(len(v) for v in buckets.values()),
        "buckets": buckets,
    }


@router.post("/recovery/batch-score")
async def batch_score(user: dict = Depends(get_current_user)):
    base = tenant_filter(user)
    base["segment"] = {"$in": ["cold", "lost"]}
    students = await db.students.find(base, {"_id": 0}).to_list(100)
    scored = 0
    for s in students:
        try:
            r = await compute_recovery_score(s)
            await db.students.update_one({"id": s["id"]}, {"$set": {
                "recovery_score": r["score"],
                "recovery_reason": r["reason"],
                "recovery_scored_at": now_iso(),
            }})
            scored += 1
        except Exception:
            continue
    return {"scored": scored, "total": len(students)}


@router.post("/recovery/sync-backlog")
async def sync_backlog(user: dict = Depends(require_roles("agency_owner", "manager"))):
    """Push every current cold/lost student for the tenant into the ads sync buffer.

    Provider-agnostic: writes one buffer row per (tenant, provider, op=add) so any
    connected ad platform (Google today, Meta tomorrow) picks the batch up on the
    next worker tick.
    """
    tenant_id = user["tenant_id"]

    student_ids = [
        s["id"]
        async for s in db.students.find(
            {
                "tenant_id": tenant_id,
                "segment": {"$in": ["cold", "lost"]},
                "marketing_consent.granted": True,
            },
            {"_id": 0, "id": 1},
        )
    ]
    if not student_ids:
        return {"buffered": 0, "providers": [], "message": "No cold/lost students with marketing consent to sync."}

    now = now_iso()
    per_provider = {}
    for provider in ADS_PROVIDERS:
        await db.sync_buffer.update_one(
            {"tenant_id": tenant_id, "provider": provider, "op": "add"},
            {
                "$setOnInsert": {
                    "tenant_id": tenant_id,
                    "provider": provider,
                    "op": "add",
                    "created_at": now,
                    "trigger": "manual_sync_backlog",
                },
                "$addToSet": {"student_ids": {"$each": student_ids}},
                "$set": {"updated_at": now},
            },
            upsert=True,
        )
        per_provider[provider] = len(student_ids)

    logger.info(
        "sync_backlog tenant=%s students=%d providers=%s",
        tenant_id, len(student_ids), list(per_provider.keys()),
    )
    await log_activity(
        tenant_id=tenant_id, actor=user,
        action="integration.sync_backlog_triggered",
        target_type="integration", target_id=None,
        target_name=", ".join(ADS_PROVIDERS),
        meta={"buffered": len(student_ids), "providers": ADS_PROVIDERS},
    )
    return {
        "buffered": len(student_ids),
        "providers": ADS_PROVIDERS,
        "per_provider": per_provider,
        "trigger": "manual_sync_backlog",
    }
