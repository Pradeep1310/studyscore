"""Integrations subsystem — third-party ad platform providers, OAuth, sync workers.

Layout:
    integrations/
        security/
            token_vault.py   # AES-256-GCM refresh-token storage (tenant-bound AAD)
        models.py            # Pydantic schemas for tenants.integrations.google_ads,
                             # integration_credentials, audience_sync_jobs
        init_db.py           # Index bootstrap + tenant defaults migration

Google-specific provider code will live under integrations/google_ads/ (Step 2+).
"""
