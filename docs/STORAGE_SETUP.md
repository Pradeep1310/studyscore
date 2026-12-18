# Object storage setup (Sprint 3)

Default remains local disk (dev only — Render disk is ephemeral).
Production: set in Render → studyscore-api → Environment:

```
STORAGE_DRIVER=s3
S3_BUCKET=<private bucket name>
S3_REGION=ap-south-1            # AWS region; for R2 use auto
S3_ENDPOINT_URL=                # AWS: leave empty. R2: https://<account-id>.r2.cloudflarestorage.com
S3_ACCESS_KEY_ID=<key>          # omit on AWS if using IAM role
S3_SECRET_ACCESS_KEY=<secret>
PUBLIC_BACKEND_URL=https://studyscore-api.onrender.com
FRONTEND_ORIGIN=https://enrolpulse.com
CORS_ORIGINS=https://enrolpulse.com,https://www.enrolpulse.com
```

Bucket rules:
- Private bucket, block all public access. Access only via presigned URLs (upload 15 min, download 6 h).
- CORS on bucket: allow PUT/GET from `https://enrolpulse.com` only, headers `Content-Type`, expose `ETag`.
- Lifecycle: abort incomplete multipart uploads after 1 day; no expiry on documents (agency records).
- Versioning on (passport/document recovery), default encryption on (SSE-S3/R2 default).
- R2 token scoped to this bucket only, Object Read & Write.

Also required this sprint: `TWILIO_AUTH_TOKEN` (webhook fail-closed),
`SENDGRID_API_KEY` + `SENDGRID_FROM_EMAIL` (password reset / invites),
optional `AUTO_DORMANCY_ENABLED=false` kill-switch,
`DORMANCY_INTERVAL_SECONDS=3600`.
