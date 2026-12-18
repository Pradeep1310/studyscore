"""Bootstrap indexes and backfill defaults for the integrations subsystem.

Called once at FastAPI startup (server.py @app.on_event("startup")).
Idempotent: safe to call on every restart.
"""

from __future__ import annotations

import logging
import re as _re
from typing import Any

import pymongo

from .models import new_google_ads_integration_dict, new_meta_ads_integration_dict

logger = logging.getLogger("erp.integrations.init_db")


async def init_integrations_db(db: Any) -> dict:
    """Idempotent bootstrap. Returns a summary dict for logging."""
    summary: dict[str, Any] = {}

    default_sub_doc = new_google_ads_integration_dict()
    result = await db.tenants.update_many(
        {"integrations.google_ads": {"$exists": False}},
        {"$set": {"integrations.google_ads": default_sub_doc}},
    )
    summary["tenants_backfilled"] = result.modified_count

    meta_default_sub_doc = new_meta_ads_integration_dict()
    meta_result = await db.tenants.update_many(
        {"integrations.meta_ads": {"$exists": False}},
        {"$set": {"integrations.meta_ads": meta_default_sub_doc}},
    )
    summary["tenants_meta_backfilled"] = meta_result.modified_count

    await db.integration_credentials.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("provider", pymongo.ASCENDING),
        ],
        name="uniq_tenant_provider",
        unique=True,
    )
    summary["integration_credentials_indexes"] = [
        "uniq_tenant_provider (unique compound)",
    ]

    await db.audience_sync_jobs.create_index(
        [
            ("status", pymongo.ASCENDING),
            ("next_attempt_at", pymongo.ASCENDING),
        ],
        name="worker_claim",
    )
    await db.audience_sync_jobs.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("created_at", pymongo.DESCENDING),
        ],
        name="tenant_recent",
    )
    await db.audience_sync_jobs.create_index(
        [("idempotency_key", pymongo.ASCENDING)],
        name="uniq_idempotency_key",
        unique=True,
    )
    summary["audience_sync_jobs_indexes"] = [
        "worker_claim",
        "tenant_recent",
        "uniq_idempotency_key",
    ]

    await db.oauth_states.create_index(
        [("nonce", pymongo.ASCENDING)],
        name="uniq_nonce",
        unique=True,
    )
    await db.oauth_states.create_index(
        [("created_at", pymongo.ASCENDING)],
        name="ttl_created_at",
        expireAfterSeconds=600,
    )
    summary["oauth_states_indexes"] = [
        "uniq_nonce",
        "ttl_created_at",
    ]

    await db.sync_buffer.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("provider", pymongo.ASCENDING),
            ("op", pymongo.ASCENDING),
        ],
        name="uniq_tenant_provider_op",
        unique=True,
    )
    await db.sync_buffer.create_index(
        [("created_at", pymongo.ASCENDING)],
        name="flush_scan",
    )
    summary["sync_buffer_indexes"] = [
        "uniq_tenant_provider_op",
        "flush_scan",
    ]

    await db.activity_logs.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("at", pymongo.DESCENDING),
        ],
        name="tenant_recent",
    )
    await db.activity_logs.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("action", pymongo.ASCENDING),
        ],
        name="tenant_action",
    )
    summary["activity_logs_indexes"] = [
        "tenant_recent",
        "tenant_action",
    ]

    await db.reconciliation_runs.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("ran_at", pymongo.DESCENDING),
        ],
        name="tenant_recent_runs",
    )
    summary["reconciliation_runs_indexes"] = [
        "tenant_recent_runs",
    ]

    await db.partners.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("name_normalized", pymongo.ASCENDING),
        ],
        name="uniq_tenant_partner_name",
        unique=True,
    )
    await db.partners.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("type", pymongo.ASCENDING),
        ],
        name="tenant_type_filter",
    )
    summary["partners_indexes"] = [
        "uniq_tenant_partner_name",
        "tenant_type_filter",
    ]

    await db.rate_cards.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("partner_id", pymongo.ASCENDING),
            ("university_id", pymongo.ASCENDING),
            ("program_level", pymongo.ASCENDING),
            ("intake", pymongo.ASCENDING),
        ],
        name="rate_resolution_key",
    )
    summary["rate_cards_indexes"] = [
        "rate_resolution_key",
    ]

    await db.commission_cases.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("student_id", pymongo.ASCENDING),
            ("university_id", pymongo.ASCENDING),
            ("program_type", pymongo.ASCENDING),
            ("intake", pymongo.ASCENDING),
        ],
        name="dup_lookup",
    )
    await db.commission_cases.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("case_status", pymongo.ASCENDING),
            ("created_at", pymongo.DESCENDING),
        ],
        name="tenant_status_recent",
    )
    await db.commission_cases.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("payer_partner_id", pymongo.ASCENDING),
            ("created_at", pymongo.DESCENDING),
        ],
        name="tenant_payer_recent",
    )
    summary["commission_cases_indexes"] = [
        "dup_lookup",
        "tenant_status_recent",
        "tenant_payer_recent",
    ]

    # Core collections (handbook §5) — idempotent.
    core_indexes = {
        "students": [
            ([("id", pymongo.ASCENDING)], {"name": "uniq_student_id", "unique": True}),
            ([("tenant_id", pymongo.ASCENDING), ("updated_at", pymongo.DESCENDING)], {"name": "tenant_updated"}),
            ([("tenant_id", pymongo.ASCENDING), ("assigned_to", pymongo.ASCENDING)], {"name": "tenant_assigned"}),
            ([("tenant_id", pymongo.ASCENDING), ("segment", pymongo.ASCENDING)], {"name": "tenant_segment"}),
            ([("tenant_id", pymongo.ASCENDING), ("email", pymongo.ASCENDING)], {"name": "tenant_email"}),
            ([("tenant_id", pymongo.ASCENDING), ("phone", pymongo.ASCENDING)], {"name": "tenant_phone"}),
        ],
        "users": [
            ([("id", pymongo.ASCENDING)], {"name": "uniq_user_id", "unique": True}),
            ([("tenant_id", pymongo.ASCENDING), ("email", pymongo.ASCENDING)], {"name": "uniq_tenant_email", "unique": True}),
        ],
        "tenants": [
            ([("id", pymongo.ASCENDING)], {"name": "uniq_tenant_id", "unique": True}),
        ],
        "reminders": [
            ([("tenant_id", pymongo.ASCENDING), ("due_at", pymongo.ASCENDING)], {"name": "tenant_due"}),
        ],
    }
    for coll_name, specs in core_indexes.items():
        created = []
        for keys, opts in specs:
            try:
                await getattr(db, coll_name).create_index(keys, **opts)
                created.append(opts["name"])
            except Exception:
                # e.g. legacy duplicates blocking a unique index: log, don't
                # abort bootstrap; remaining indexes still apply.
                logger.exception("index %s.%s failed (non-fatal)", coll_name, opts["name"])
        summary[f"{coll_name}_indexes"] = created

    slug_rx = _re.compile(r"[^a-z0-9]+")

    async def kebab(name: str) -> str:
        slug = slug_rx.sub("-", (name or "").lower()).strip("-")
        return slug or "agency"

    slug_filter = {
        "$or": [
            {"slug": {"$exists": False}},
            {"slug": None},
        ]
    }
    slug_projection = {
        "_id": 0,
        "id": 1,
        "name": 1,
    }

    tenants_needing_slug = db.tenants.find(slug_filter, slug_projection)

    used_filter = {"slug": {"$exists": True}}
    used_projection = {
        "_id": 0,
        "slug": 1,
    }

    used: set[str] = set()

    async for existing in db.tenants.find(used_filter, used_projection):
        if existing.get("slug"):
            used.add(existing["slug"])

    slug_backfill = 0

    async for tenant in tenants_needing_slug:
        base = await kebab(tenant["name"])
        slug = base
        suffix = 2

        while slug in used:
            slug = f"{base}-{suffix}"
            suffix += 1

        used.add(slug)

        await db.tenants.update_one(
            {"id": tenant["id"]},
            {"$set": {"slug": slug}},
        )

        slug_backfill += 1

    summary["tenants_slug_backfilled"] = slug_backfill

    await db.tenants.create_index(
        [("slug", pymongo.ASCENDING)],
        name="uniq_slug",
        unique=True,
        sparse=True,
    )
    summary["tenants_indexes"] = [
        "uniq_slug (unique, sparse)",
    ]

    logger.info("Integrations DB bootstrap complete: %s", summary)

    return summary
