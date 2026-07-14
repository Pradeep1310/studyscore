"""Bootstrap indexes and backfill defaults for the integrations subsystem.

Called once at FastAPI startup: server.py @app.on_event("startup").

Idempotent: safe to call on every restart.

What this does:
1. Ensures the integrations.google_ads default sub-doc exists on every tenant.
2. Creates the unique compound index on integration_credentials.
3. Creates queue indexes on audience_sync_jobs.
4. Creates TTL and uniqueness indexes on oauth_states.
"""

from __future__ import annotations

import logging
import re as _re
from typing import Any

import pymongo

from .models import new_google_ads_integration_dict, new_meta_ads_integration_dict

logger = logging.getLogger("erp.integrations.init_db")


async def init_integrations_db(db: Any) -> dict:
    """Run idempotent database bootstrap tasks.

    Args:
        db: Motor async database handle.
    """
    summary: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # 1. Backfill tenants.integrations.google_ads defaults
    # ------------------------------------------------------------------
    default_sub_doc = new_google_ads_integration_dict()
    result = await db.tenants.update_many(
        {"integrations.google_ads": {"$exists": False}},
        {"$set": {"integrations.google_ads": default_sub_doc}},
    )
    summary["tenants_backfilled"] = result.modified_count

    if result.modified_count:
        logger.info(
            "Backfilled integrations.google_ads on %d tenants",
            result.modified_count,
        )

    # ------------------------------------------------------------------
    # 1b. Backfill tenants.integrations.meta_ads defaults
    # ------------------------------------------------------------------
    meta_default_sub_doc = new_meta_ads_integration_dict()
    meta_result = await db.tenants.update_many(
        {"integrations.meta_ads": {"$exists": False}},
        {"$set": {"integrations.meta_ads": meta_default_sub_doc}},
    )
    summary["tenants_meta_backfilled"] = meta_result.modified_count

    if meta_result.modified_count:
        logger.info(
            "Backfilled integrations.meta_ads on %d tenants",
            meta_result.modified_count,
        )

    # ------------------------------------------------------------------
    # 2. integration_credentials — isolated secrets collection
    # ------------------------------------------------------------------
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

    # ------------------------------------------------------------------
    # 3. audience_sync_jobs — durable queue and audit trail
    # ------------------------------------------------------------------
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
        "worker_claim (status, next_attempt_at)",
        "tenant_recent (tenant_id, created_at desc)",
        "uniq_idempotency_key (unique)",
    ]

    # ------------------------------------------------------------------
    # 4. oauth_states — CSRF/tenant binding with 10-minute TTL
    # ------------------------------------------------------------------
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
        "uniq_nonce (unique)",
        "ttl_created_at (TTL 600s)",
    ]

    # ------------------------------------------------------------------
    # 5. sync_buffer — per-(tenant, provider, op) buffer rows
    # ------------------------------------------------------------------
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
        "uniq_tenant_provider_op (unique compound)",
        "flush_scan (created_at asc)",
    ]

    # ------------------------------------------------------------------
    # 5b. activity_logs — enterprise audit trail
    # ------------------------------------------------------------------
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
        "tenant_recent (tenant_id, at desc)",
        "tenant_action (tenant_id, action)",
    ]

    # ------------------------------------------------------------------
    # 5c. reconciliation_runs — durable audit trail for the Report Card
    # ------------------------------------------------------------------
    await db.reconciliation_runs.create_index(
        [
            ("tenant_id", pymongo.ASCENDING),
            ("ran_at", pymongo.DESCENDING),
        ],
        name="tenant_recent_runs",
    )
    summary["reconciliation_runs_indexes"] = [
        "tenant_recent_runs (tenant_id, ran_at desc)",
    ]

    # ------------------------------------------------------------------
    # 5d. partners — payer entities for the Commission Case Platform
    # ------------------------------------------------------------------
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
        "uniq_tenant_partner_name (unique compound)",
        "tenant_type_filter",
    ]

    # ------------------------------------------------------------------
    # 5f. rate_cards — institution x program_level x intake, partner-scoped
    # ------------------------------------------------------------------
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
        "rate_resolution_key (compound, non-sparse)",
    ]

    # ------------------------------------------------------------------
    # 5g. commission_cases — case ledger for the Commission Case Platform
    # ------------------------------------------------------------------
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
        "dup_lookup (compound, non-unique)",
        "tenant_status_recent (tenant_id, case_status, created_at desc)",
        "tenant_payer_recent (tenant_id, payer_partner_id, created_at desc)",
    ]

    # ------------------------------------------------------------------
    # 6. tenants.slug — unique kebab-case identifier used by public webhooks
    # ------------------------------------------------------------------
    slug_rx = _re.compile(r"[^a-z0-9]+")

    async def kebab(name: str) -> str:
        slug = slug_rx.sub("-", (name or "").lower()).strip("-")
        return slug or "agency"

    tenants_needing_slug = db.tenants.find(
        {
            "$or": [
                {"slug": {"$exists": False}},
                {"slug": None},
            ]
        },
        )
        {
            "_id": 0,
            "id": 1,
            "name": 1,
        },
        )
    used: set[str] = set()

    async for existing in db.tenants.find(
        {"slug": {"$exists": True}},
        {
            "_id": 0,
            "slug": 1,
        },
    ):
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
