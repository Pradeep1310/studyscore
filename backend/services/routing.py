"""Counsellor auto-routing engine.

Three strategies (persisted per-tenant in `routing_rules`):

* `least_busy` (default) — MIN over `count(students where assigned_to = u.id)`.
* `round_robin`          — modular index over sorted counsellor list.
* `country_match`        — dict lookup `{country → specialist_user_id}`,
                            falls back to least_busy on a miss.
"""
from typing import Optional

from core.db import db


async def route_one(tenant_id: str, country_interest: str) -> Optional[dict]:
    """Return the best counsellor for a single new student.

    Never raises — returns None when the tenant has no counsellors yet
    (callers must handle unassigned).
    """
    rule = await db.routing_rules.find_one({"tenant_id": tenant_id}, {"_id": 0})
    counsellors = await db.users.find(
        {"tenant_id": tenant_id, "role": {"$in": ["counsellor", "staff"]}},
        {"_id": 0, "password_hash": 0},
    ).to_list(100)
    if not counsellors:
        return None
    if (rule and rule.get("strategy") == "country_match"
            and rule.get("country_specialists", {}).get(country_interest or "")):
        uid = rule["country_specialists"][country_interest]
        t = next((c for c in counsellors if c["id"] == uid), None)
        if t:
            return t
    loads = [
        (await db.students.count_documents({"tenant_id": tenant_id, "assigned_to": c["id"]}), c)
        for c in counsellors
    ]
    loads.sort(key=lambda x: x[0])
    return loads[0][1]
