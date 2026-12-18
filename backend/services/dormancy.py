"""Auto-dormancy: age students into cold/lost by days since last contact.

Thresholds match recovery buckets: >=30d -> cold, >=60d -> lost
(90d+ stays lost, surfaced in the 90d_plus recovery bucket).
Downgrade-only, idempotent, tenant-safe (per-student tenant_id preserved),
skips segment_locked (manual override) and enrolled students.
Ads buffer triggered only for consented, non-minor students; the worker
normalize gate re-checks consent/minor on delivery regardless.
Kill-switch: AUTO_DORMANCY_ENABLED=false. Interval: DORMANCY_INTERVAL_SECONDS.
"""
import asyncio
import os
from datetime import datetime, timezone

from core.logger import logger
from core.tenancy import log_activity, now_iso

_RANK = {"hot": 0, "warm": 1, "cold": 2, "lost": 3}
_task = None


def target_segment(days: int):
    if days >= 60:
        return "lost"
    if days >= 30:
        return "cold"
    return None


def _days_since(student: dict, now: datetime):
    raw = student.get("last_contact_at") or student.get("created_at")
    if not raw:
        return None
    try:
        d = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
    except Exception:
        return None
    return (now - d).days


async def run_dormancy_once(db, now=None, limit=1000) -> dict:
    now = now or datetime.now(timezone.utc)
    changed = skipped_locked = 0
    cursor = db.students.find(
        {"segment": {"$in": ["hot", "warm", "cold"]},
         "stage": {"$ne": "enrolled"}},
        {"_id": 0})
    students = await cursor.to_list(limit)
    for s in students:
        if s.get("segment_locked"):
            skipped_locked += 1
            continue
        days = _days_since(s, now)
        if days is None:
            continue
        target = target_segment(days)
        if not target or _RANK[target] <= _RANK.get(s.get("segment"), 1):
            continue
        old = s["segment"]
        res = await db.students.update_one(
            {"id": s["id"], "tenant_id": s["tenant_id"], "segment": old},
            {"$set": {"segment": target, "updated_at": now_iso(),
                      "segment_auto_at": now_iso()},
             "$push": {"timeline": {"at": now_iso(), "by": "System",
                       "event": f"Auto-dormancy: {old} → {target} ({days}d since contact)"}}})
        if not getattr(res, "modified_count", 1):
            continue
        changed += 1
        s["segment"] = target
        await log_activity(s["tenant_id"], None, action="student.auto_dormancy",
                           target_type="student", target_id=s["id"],
                           target_name=s.get("full_name"),
                           meta={"from": old, "to": target, "days": days})
        consent = (s.get("marketing_consent") or {}).get("granted") is True
        if consent and s.get("is_minor") is not True:
            from integrations.google_ads.triggers import on_student_segment_change
            await on_student_segment_change(db, s, old, target)
    if changed:
        logger.info("auto-dormancy changed=%d skipped_locked=%d", changed, skipped_locked)
    return {"changed": changed, "skipped_locked": skipped_locked,
            "scanned": len(students)}


async def _loop(db):
    interval = int(os.environ.get("DORMANCY_INTERVAL_SECONDS", "3600"))
    while True:
        try:
            await run_dormancy_once(db)
        except Exception:
            logger.exception("auto-dormancy run failed (non-fatal)")
        await asyncio.sleep(max(60, interval))


def start_dormancy_worker(db):
    global _task
    if os.environ.get("AUTO_DORMANCY_ENABLED", "true").lower() == "false":
        logger.warning("AUTO_DORMANCY_ENABLED=false — dormancy worker not started")
        return None
    _task = asyncio.create_task(_loop(db), name="auto_dormancy")
    logger.info("auto-dormancy worker started")
    return _task
