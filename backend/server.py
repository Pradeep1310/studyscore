"""Enrollment Recovery Platform — FastAPI entry point.

Post-refactor this file is thin: import the modularised routers, wire
middleware + startup/shutdown events, and re-export the handful of
symbols that `integrations/*.py` reaches back for.

The heavy lifting lives in:
    core/       shared primitives (db, config, security, tenancy, logger)
    models/     Pydantic request/response bodies
    services/   business logic (dedup, routing, otp, ai, reroute)
    routes/     HTTP surface — one file per domain
    integrations/  ads subsystem (google_ads, meta_ads, shared token vault)
"""
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

# --- Core primitives (re-exported for `from server import …` compatibility) --
from core.config import CORS_ORIGINS
from core.db import client, db
from core.logger import logger
from core.security import get_current_user, require_roles
from core.tenancy import log_activity, tenant_filter, student_query_filter, now_iso  # noqa: F401

# --- Route table --------------------------------------------------------
from routes import api

# --- Integrations sub-app (own /api/integrations/* prefix) --------------
from integrations.google_ads.routes import router as google_ads_router
from integrations.meta_ads.routes import router as meta_ads_router


app = FastAPI(title="Enrollment Recovery Platform")
app.include_router(api)
app.include_router(google_ads_router)
app.include_router(meta_ads_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup_bootstrap():
    """Idempotent bootstrap: indexes + sub-doc defaults + start workers."""
    from integrations.init_db import init_integrations_db
    from integrations.google_ads.log_redaction import install_global_filter
    from integrations.google_ads.worker import start_worker
    from integrations.meta_ads.worker import start_worker as start_meta_worker

    install_global_filter([
        "erp.integrations", "erp.integrations.vault",
        "erp.integrations.google_ads.oauth",
        "erp.integrations.google_ads.routes",
        "erp.integrations.google_ads.datamanager",
        "erp.integrations.google_ads.worker",
        "erp.integrations.google_ads.triggers",
        "erp.integrations.meta_ads.oauth",
        "erp.integrations.meta_ads.routes",
        "erp.integrations.meta_ads.datamanager",
        "erp.integrations.meta_ads.worker",
    ])

    try:
        await init_integrations_db(db)
    except Exception:
        logger.exception("integrations bootstrap failed (non-fatal at startup)")

    # Consent capture/withdrawal + minor/removal gates ship in this sprint,
    # so workers may start. Each is guarded: one failing must not block boot.
    import os
    if os.environ.get("ADS_WORKERS_ENABLED", "true").lower() != "false":
        for name, starter in (("google_ads", start_worker), ("meta_ads", start_meta_worker)):
            try:
                starter(db)
                logger.info("%s worker started", name)
            except Exception:
                logger.exception("%s worker failed to start (non-fatal)", name)
    else:
        logger.warning("ADS_WORKERS_ENABLED=false — ads workers not started")

    try:
        from services.dormancy import start_dormancy_worker
        start_dormancy_worker(db)
    except Exception:
        logger.exception("auto-dormancy worker failed to start (non-fatal)")



@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
