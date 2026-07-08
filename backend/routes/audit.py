"""Immutable audit trail — owner-only paginated read."""
from typing import Optional

from fastapi import APIRouter, Depends

from core.db import db
from core.security import require_roles


router = APIRouter(tags=["audit"])


@router.get("/audit-logs")
async def list_audit_logs(
    page: int = 1,
    per_page: int = 25,
    action: Optional[str] = None,
    target_type: Optional[str] = None,
    user: dict = Depends(require_roles("agency_owner")),
):
    """Paginated, tenant-scoped audit trail.

    Returns {total, page, per_page, pages, items[]}. Filters by exact
    action string and/or target_type (student | integration | tenant).
    """
    per_page = max(10, min(per_page, 100))
    page = max(page, 1)

    q: dict = {"tenant_id": user["tenant_id"]}
    if action:
        q["action"] = action
    if target_type:
        q["target_type"] = target_type

    total = await db.activity_logs.count_documents(q)
    items = await (
        db.activity_logs
        .find(q, {"_id": 0})
        .sort("at", -1)
        .skip((page - 1) * per_page)
        .limit(per_page)
        .to_list(per_page)
    )
    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": max(1, (total + per_page - 1) // per_page),
        "items": items,
    }
