"""Student deduplication.

A student is a duplicate when (tenant_id, normalized_email) OR
(tenant_id, normalized_phone) already resolves to another student. Empty /
null identifiers are ignored (no false positives on partial records).

The same three ingest paths (authenticated POST, CSV import, public webhook)
all consult `find_duplicate_student()` so the funnel is consistent.
"""
import re as _re
from typing import Optional

from core.db import db


def norm_email(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    e = raw.strip().lower()
    return e or None


def norm_phone(raw: Optional[str]) -> Optional[str]:
    """Strip whitespace / dashes / parens / dots; keep the leading '+' if present."""
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None
    plus = s.startswith("+")
    digits = _re.sub(r"\D", "", s)
    if not digits:
        return None
    # Fallback: last 10 digits comparison catches "+91 98..." vs "098..." vs "98..."
    return ("+" + digits) if plus else digits


async def find_duplicate_student(
    tenant_id: str,
    email: Optional[str],
    phone: Optional[str],
    exclude_id: Optional[str] = None,
) -> Optional[dict]:
    """Return the existing student doc for this tenant matching email OR phone.

    Matching is case-insensitive on email and strips punctuation on phone.
    For phones we also compare the LAST 10 DIGITS to catch same-number-
    different-country-code entries (e.g. `+91 9876543210` vs `9876543210`).
    """
    ne = norm_email(email)
    np = norm_phone(phone)
    if not ne and not np:
        return None

    or_clauses: list[dict] = []
    if ne:
        or_clauses.append({"email": {"$regex": f"^{_re.escape(ne)}$", "$options": "i"}})
    if np:
        tail = np.lstrip("+")[-10:] if len(np.lstrip("+")) >= 10 else None
        phone_clauses: list[dict] = [{"phone": np}]
        if tail:
            phone_clauses.append({"phone": {"$regex": f"{tail}$"}})
        or_clauses.append({"$or": phone_clauses})

    q: dict = {"tenant_id": tenant_id, "$or": or_clauses}
    if exclude_id:
        q["id"] = {"$ne": exclude_id}
    return await db.students.find_one(q, {"_id": 0})
