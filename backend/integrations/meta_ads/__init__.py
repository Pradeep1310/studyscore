"""Meta (Facebook) Ads Custom Audience integration.

Mirrors the Google Ads architecture:
 - OAuth 2.0 with signed state token (CSRF + tenant binding)
 - AES-256-GCM secret vault (shared with Google — different `provider` key)
 - Buffered sync queue → durable audience_sync_jobs → worker → Meta API
 - Retry policy + reauth flow
 - Log redaction (raw email/phone/hashes are scrubbed in every logger)

Endpoint routes are exposed at /api/integrations/meta/*.
"""
