# Enrollment Recovery Platform — PRD

## Original Problem Statement
Multi-tenant SaaS for international education agencies that turns dormant student leads into enrolled students. Each agency has isolated data; a global Super Admin manages tenants, plans, and platform metrics. Modules requested: Student CRM, Pipeline Recovery (Hot/Warm/Cold/Lost), AI Counsellor Assistant, Country KB, University Directory, SOP Library, Analytics Dashboard. Roles: Super Admin, Agency Owner, Manager, Counsellor, Staff.

## User Personas
- **Super Admin** — Platform operator. Sees all agencies and platform-wide stats.
- **Agency Owner** — Full access within their tenant. Self-signup creates new tenant.
- **Counsellor** — Day-to-day operator. Manages students, uses AI Counsellor, sends WhatsApp/email.
- **Manager / Staff** — roles wired in JWT, views reuse counsellor surface.

## Core Requirements (static)
- Strict multi-tenant isolation (every query scoped via `tenant_id` from JWT).
- Role-based access (FastAPI guards + React `<Protected roles={...}>`).
- API-first, all routes under `/api`.
- AI via Claude Sonnet 4.5 (`claude-sonnet-4-5-20250929`) using `emergentintegrations` + `EMERGENT_LLM_KEY`.
- WhatsApp via Twilio; Email via SendGrid (stub when not configured).

## What's Been Implemented

### Phase 1 (Feb 2026) — 100% green
1. Multi-tenant JWT auth (super_admin / agency_owner / counsellor).
2. Student CRM (search, filter, CRUD, segments hot/warm/cold/lost, stages inquiry→enrolled, timeline, notes).
3. AI Counsellor Assistant — 5 tasks (recommend, whatsapp, email, objection, next_action).
4. Analytics Dashboard (KPIs, segment breakdown, application funnel).
5. Super Admin agencies + platform stats.
6. Design system: Fraunces serif + Manrope sans, warm terracotta/ochre palette.

### Phase 2 (Feb 2026) — 100% green
1. **Kanban board** at `/board` — toggle between Segment (4 cols) and Stage (6 cols); HTML5 drag-and-drop posts to `/api/kanban/move` and persists.
2. **Follow-up reminders** — manual reminders (date + note) per student; backend GET `/api/reminders?scope=due_today|overdue|upcoming`; auto recovery queue at `/api/recovery/queue` buckets dormant Cold/Lost students into 30d/60d/90d+ by `last_contact_at`. Dedicated `/recovery` page surfaces both.
3. **Twilio WhatsApp send** — `POST /api/students/{id}/whatsapp`; uses TWILIO_* env; gracefully returns 502 with provider error and logs failure to student timeline if FROM number is not WhatsApp-enabled.
4. **SendGrid email stub** — `POST /api/students/{id}/email`; returns `{status: not_configured, draft_saved: true}` when SENDGRID_API_KEY empty; logs 'Email drafted' to timeline. Real send wires automatically once keys are added to `.env`.

### Phase 3 P0 (Feb 2026) — 100% green
1. **AI Recovery Score** — Claude Sonnet 4.5 scores each student 0-100 with a one-sentence reason. Single: `POST /api/students/{id}/recovery-score`. Batch: `POST /api/recovery/batch-score`. Score + reason persist on student doc; UI shows score block on StudentDetail and a Score column in Recovery dormancy buckets.
2. **Twilio inbound webhook** — public `POST /api/webhooks/twilio/inbound` (form-encoded) matches incoming WhatsApp messages by phone number (trailing 10 digits) and appends `WhatsApp REPLY: …` to the student's timeline (also updates `last_contact_at`). Unmatched messages saved to `webhook_unmatched` collection for triage. Returns valid TwiML.

### Phase 3 P1 (Feb 2026) — 100% green
1. **SendGrid real email send** — `POST /api/students/{id}/email` now uses live SendGrid (`pradeep@studyscore.in` verified sender). Returns `{status:'sent'}`, updates `last_contact_at`, logs 'Email sent' to timeline. Graceful 502 on provider error.
2. **Twilio WhatsApp sender approved** (`+918839911319`). Outbound `POST /api/students/{id}/whatsapp` now lives.
3. **Manager/Staff assignment system** —
   - `POST /api/team/users` (owner/manager) — invite teammate (manager / counsellor / staff).
   - `GET /api/team/users` — roster for assignment dropdowns.
   - `PUT /api/students/{id}/assign {user_id|null}` — assign or unassign.
   - `GET /api/analytics/team` (owner/manager) — per-counsellor productivity: assigned, hot, enrolled, conversion %, avg AI score.
   - `GET /api/students?assigned=me|unassigned|{user_id}` — filter.
   - New `/team` page with productivity table + invite modal.
   - Students table now shows Assigned column + "Assigned to me" filter chip.
   - StudentDetail has Assigned-to dropdown.
   - Demo accounts expanded: Manager (Suresh Kumar) + 2nd Counsellor (Priya Sharma). 80% of seeded students pre-assigned.

## Prioritized Backlog — Phase 3+

**P0**
- Manager/Staff dashboards with assignment + "assigned to me" filters.
- WhatsApp/SendGrid two-way: receive replies, attach to student timeline (webhooks).
- Recovery Score (AI-computed 0-100 likelihood) — sort dormant by potential.

**P1**
- Country Knowledge Base (visa, tuition, work rights, scholarships, comparator).
- University Directory (search by course, intake, fees, commission, deadlines).
- SOP / Operations Library with downloadable checklists.
- Audit logs + in-app notifications.
- Bulk CSV import + dedupe.

**P2**
- Subscription billing (Stripe).
- Counsellor productivity scorecards & gamification.
- Super-admin AI prompt editor; per-agency prompt templates.

### Destination Re-Routing Engine (Feb 2026) — 100% green
1. Admin CRUD for `destinations`, `rerouting_rules`, `university_shortlists` at `/admin/reroute` (Super Admin only).
2. Deterministic matching engine `/api/students/{id}/rerouting-recommendations` — strict DB-only facts, no AI.
3. AI re-engagement message drafter (`POST /api/generate-message`) — Claude Sonnet 4.5, <80 words, never invents facts.
4. **Bulk CSV import + Clear-all** on all 3 collections (29 Jun 2026):
   - `POST /api/admin/{destinations|rerouting-rules|university-shortlists}/import` with `{csv_text, execute}` — preview mode + execute mode, FK validation against destinations collection, descriptive skip reasons.
   - `DELETE /api/admin/{destinations|rerouting-rules|university-shortlists}/all` — declared BEFORE `/{id}` routes to avoid FastAPI route shadowing.
   - Frontend modals `CSVImportModal.jsx` + `ClearAllConfirm.jsx` wired into all 3 panels with preview/confirm flow + 'type to confirm' destructive guard.
   - Bug fix: restored `FIELDS`/`BANDS` constants (previous rename to DEFAULT_ broke Rule/Shortlist editors).
   - Verified: iteration_16.json — 16/16 backend pytest + all frontend flows pass.

### Mobile OTP Login (Feb 2026) — 100% green
Twilio SMS/WhatsApp OTP login flow + mobile responsive sidebar.

### Google Customer Match Sync Subsystem — Step 1 (06 Jul 2026) — 100% green
Foundation for the multi-tenant Google Data Manager API integration (Customer Match audiences from `cold`/`lost` segment transitions).

1. **DB schema:**
   - Extended `tenants.integrations.google_ads` sub-doc (no secrets): `connected`, `connection_status` (enum: disconnected|connected_pending_config|connected|reauth_required|error), `google_customer_id`, `login_account_id`, `user_list_id`, `tos_confirmed`, `connected_email`, `connected_by_user_id`, `connected_at`, `last_sync_at`, `last_error`. Backfilled on 2 existing tenants via idempotent startup bootstrap.
   - New isolated `integration_credentials` collection (secrets only). Unique compound index `{tenant_id:1, provider:1}` — verified enforcing (DuplicateKeyError on second insert).
   - New `audience_sync_jobs` durable queue collection. Indexes: `worker_claim (status, next_attempt_at)`, `tenant_recent (tenant_id, created_at desc)`, `uniq_idempotency_key` (unique).
   - New `oauth_states` collection with `uniq_nonce` (unique) + TTL 600s on `created_at` — pre-provisioned for Step 2 OAuth flow.
2. **Security vault — `/app/backend/integrations/security/token_vault.py`:**
   - AES-256-GCM authenticated encryption. 12-byte fresh nonce per call. Base64 storage. `key_version` beside ciphertext for rolling key rotation.
   - **AAD tenant-binding: `f"{provider}:{tenant_id}"`** — cross-tenant ciphertext copy fails GCM auth (VERIFIED — see `/app/backend/tests/test_token_vault.py::test_cross_tenant_ciphertext_copy_fails_authentication`).
   - 18/18 unit tests pass: roundtrip, nonce uniqueness, cross-tenant/cross-provider/bit-flip auth-failure, key rotation, config guards, `from_env()` factory.
3. **Env vars added:** `TOKEN_ENC_KEYS` (JSON version→hex map), `TOKEN_ENC_KEY_ACTIVE` (int).
4. **Files:** `/app/backend/integrations/{__init__.py, models.py, init_db.py}`, `/app/backend/integrations/security/{__init__.py, token_vault.py}`, `/app/backend/tests/test_token_vault.py`.
5. **Wired into `server.py`:** `@app.on_event("startup")` calls `init_integrations_db(db)` — idempotent.

### Google Customer Match Sync Subsystem — Step 2 (06 Jul 2026) — 100% green
OAuth 2.0 flow (permanent offline access) + Settings UI + all 7 endpoints wired.

1. **Frontend** — new `/settings/integrations` page (`agency_owner` + `manager`):
   - `Settings.jsx` renders two side-by-side cards. Meta card is a placeholder stub (module ships separately). Google Ads card is fully interactive.
   - State-driven rendering: `disconnected` (Connect button), `connected_pending_config` (Customer ID input masked `XXX-XXX-XXXX` + advanced MCC + user_list_id + ToS checkbox), `connected` (summary stats + audit log of last 10 sync jobs + Validate + Disconnect), `reauth_required` (amber banner + Reconnect), `error` (red banner with `message_safe`).
   - Nav entry `Integrations` (Plug icon) added to `Layout.jsx`. Route added to `App.js`.
2. **Backend routes** (`/app/backend/integrations/google_ads/routes.py`):
   - `GET /api/integrations/google/status` — tenant sub-doc hydration
   - `GET /api/integrations/google/connect` — returns `{"authorization_url": ...}`. Frontend then does `window.location.href = ...`. (We can't 302 from a JWT-in-localStorage-authenticated request; the state token still carries CSRF + tenant identity through Google and back.) Rate-limited: 10 attempts/hour/tenant.
   - `GET /api/integrations/google/callback` — **PUBLIC**. Verifies HMAC state via `hmac.compare_digest`, atomically consumes single-use nonce, exchanges code, revokes any prior credential, encrypts new refresh token via `token_vault`, upserts to `integration_credentials`, marks tenant `connected_pending_config`, redirects to `/settings/integrations?google=configure`. All error paths surface generic redirect flags — no info leak.
   - `POST /api/integrations/google/config` — validates 10-digit customer_id regex `^\d{10}$` (dashes stripped server-side), optional MCC + user_list_id, requires `tos_accepted:true`. Promotes tenant to `connected` when user_list_id supplied.
   - `POST /api/integrations/google/validate` — Step 2 stub: decrypts credential via vault to prove roundtrip. Step 3 will replace with real Data Manager `validateOnly:true` ingest.
   - `POST /api/integrations/google/disconnect` — revokes at Google (best-effort), hard-deletes credential, resets tenant sub-doc to defaults.
   - `GET /api/integrations/google/jobs?limit=10` — recent `audience_sync_jobs` for the UI audit log.
3. **OAuth helpers** (`/app/backend/integrations/google_ads/oauth.py`):
   - `sign_state()` — HMAC-SHA256 signed payload `{t, u, n, exp}` (10-min TTL). Inserted into `oauth_states` with unique nonce + TTL index for auto-purge.
   - `verify_and_consume_state()` — constant-time HMAC compare, expiry check, atomic `find_one_and_update` single-use flip with tenant/user cross-check. Every rejection returns identical opaque `ValueError` (no replay/expiry/tamper signal).
   - `build_authorization_url()` — points to correct `https://accounts.google.com/o/oauth2/v2/auth` (**the spec explicitly corrects the draft's `https://google.com`**). Includes `access_type=offline` + `prompt=consent` — guarantees refresh token on every connect.
   - `exchange_code()`, `revoke_refresh_token()` (never raises), `extract_email_from_id_token()`.
4. **Env vars added:** `STATE_SIGNING_KEY`, `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`, `GOOGLE_DM_SCOPE`, `FRONTEND_ORIGIN`.
5. **Testing:** 11 new OAuth tests + 18 vault tests = **29/29 green.** Coverage includes state roundtrip, single-use replay rejection, signature tampering, expiry, tenant-swap-with-DB-write attack, auth URL correctness, mocked code exchange, revoke resilience, per-tenant vault encryption.

### Google Customer Match Sync Subsystem — Step 3 (06 Jul 2026) — 100% green
Identity normalization + buffering + async worker + outbound Data Manager ingestion. **Module complete end-to-end.**

1. **Normalization layer** (`/app/backend/integrations/google_ads/normalize.py`):
   - Email: lowercase + trim; Gmail/Googlemail dot removal (`j.o.h.n.doe@gmail.com` → `johndoe@gmail.com`). Non-Gmail domains preserve dots.
   - Phone: India-default E.164 rules — `+CC` passthrough, 10-digit → `+91`, 11-digit `0`-prefix → strip and prefix `+91`, 12-digit `91`-prefix → prefix `+`, else `None`.
   - SHA-256 lowercase-hex hashing (`encoding: HEX` for the API).
   - Quarantine reasons: `no_email_or_phone`, `unparseable_phone`, `unparseable_email`, `consent_missing` — never silently dropped, always audit-logged on the job.
2. **Async worker** (`/app/backend/integrations/google_ads/worker.py`):
   - Buffer flusher: `sync_buffer` row → `audience_sync_jobs`. Flush when ≥10 min old OR ≥2000 members. Idempotency key SHA-256(`tenant|op|list_id|sorted(student_ids)|10-min-bucket`) — unique index blocks duplicate creation.
   - `worker_tick()`: atomic `find_one_and_update(status: queued → running)` claim, decrypt refresh token via vault, mint access token (cached 50min per-tenant), normalize students, build `audienceMembers:ingest`/`:remove` payload with `compositeData` wrapper, POST, update job + per-student `ads_sync.google.member` flag + tenant `last_sync_at`.
   - Retry taxonomy: `RETRY_ONCE` (30s) · `RETRY_SHORT` (exp backoff cap 15min) · `RETRY_LONG` (15/60/120min) · `AUTH_TERMINAL` → skipped_reauth + tenant flipped to `reauth_required` + credential wiped + revoke attempted · `CONFIG_TERMINAL`/`DATA_TERMINAL` → dead_letter. Max 6 attempts.
   - Background loop starts on FastAPI startup, drains up to 5 jobs per 10-second interval.
3. **Data Manager client** (`/app/backend/integrations/google_ads/datamanager.py`):
   - Per-tenant access-token cache (50-min TTL).
   - Payload builder for `compositeData.userData.userIdentifiers[]` with `consent: {adUserData: CONSENT_GRANTED, adPersonalization: CONSENT_GRANTED}`, ToS assertion when `tos_confirmed`, `encoding: HEX`, `validateOnly` flag, MCC `loginAccount` when configured.
   - Structured `DataManagerError` with retry_class + code + `message_safe`.
   - 403 reason mapping (`TOS_NOT_ACCEPTED`, `LIST_NOT_FOUND`, `PERMISSION_DENIED`).
4. **Trigger hooks** (`/app/backend/integrations/google_ads/triggers.py`):
   - `on_student_segment_change()` — instrumented on `PUT /api/students/{id}` + `POST /api/kanban/move` in server.py. Best-effort, never breaks the request. Skips when tenant not connected.
   - Rule: entering `{cold, lost}` from non-dormant → buffer `add`. Leaving `{cold, lost}` → buffer `remove`. Multiple students merge into ONE buffer row per (tenant, op) via `$addToSet`.
5. **Log redaction** (`/app/backend/integrations/google_ads/log_redaction.py`):
   - `SensitiveDataFilter` installed on root + every named integrations logger. Scrubs OAuth refresh tokens (`1//…`), access tokens (`ya29.…`), Bearer headers, auth codes (`4/…`), raw emails, phones (`+CC…`), SHA-256 hex digests (64 lowercase hex). Preserves tenant IDs, job IDs, HTTP status codes.
   - Idempotent `install_global_filter()` runs at FastAPI startup.
6. **DB changes:**
   - `sync_buffer` collection: unique compound index `{tenant_id, provider, op}`, plus `flush_scan (created_at asc)`. Bootstrapped in `init_db.py`.
   - Backfilled `marketing_consent: {granted: true, granted_at}` on all existing tenant students (opt-in was implicit; explicit consent flag is now first-class per §10).
7. **Testing: 44 new tests + 29 prior = 73/73 integrations tests · 89/89 total suite green.** Coverage: normalization golden vectors (Gmail dot / India +91 8-input equivalence), consent gating, log redaction of all 7 sensitive categories, trigger buffer entry/exit/no-op/skip-when-disconnected, flusher stale-vs-fresh, worker happy-path with payload shape assertion, 429 retry scheduling, `invalid_grant` → full reauth flow, 400 → dead_letter, empty-queue no-op.

### Bulk Sync + Public Webhook + Reconciliation (06 Jul 2026) — 100% green
Closes P1/P2 backlog items after the Google Customer Match module.

1. **`POST /api/recovery/sync-backlog`** (agency_owner/manager) — one-shot bulk buffer of all current `cold`/`lost` + consented students to BOTH `google_ads` and `meta_ads` (provider-agnostic — Meta rows sit in the buffer awaiting the future Meta worker). Uses `$addToSet` so re-clicks are idempotent.
2. **"Sync Existing Backlog to Ads" button** on Recovery page — spinner during POST, toast on success ("Successfully buffered X existing cold leads for synchronization" + provider list), disabled when no dormant students exist.
3. **`POST /api/public/leads/{tenant_slug}`** — UNAUTHENTICATED website intake webhook.
   - Rate limit: 60 successful leads/hour/tenant.
   - Honeypot field `website` — bots silently 200 without creating a lead.
   - Empty `full_name` → 400. Unknown slug → 404 (same message to avoid tenant enumeration).
   - Auto-routes via existing `_route_one` strategy. New student defaults: `segment=hot, stage=inquiry, source=website, marketing_consent.granted=true`, timeline event "Lead captured via website → auto-routed to X".
   - `GET /api/integrations/webhook-embed` (tenant admin) returns the endpoint URL + a copy-paste curl snippet.
4. **Tenant slug** — added `slug` field to `tenants` collection (kebab-case from name, digit-suffixed on collision). Signup auto-generates it. Bootstrap backfills existing tenants. Unique sparse index `uniq_slug`.
5. **Nightly reconciliation** (`/app/backend/integrations/google_ads/reconciliation.py`) — 24h-per-tenant cooldown persisted on `integrations.google_ads.last_reconciled_at`. Pass 1: dormant + consented + not-yet-member → buffer add. Pass 2: member=true but no longer dormant → buffer remove. Batch cap 2000 members. Runs inside the existing worker background loop every ~15 min (skips itself when nothing is due).
6. **Testing:** 10 new tests + prior 89 = **99/99 total suite green** (serially). Coverage: unauthenticated webhook happy path, empty-name rejection, unknown-slug 404, honeypot silent 200, no-auth-header allowed, sync-backlog buffers to both providers with correct trigger tag, RBAC blocks counsellor, reconciliation reconciles dormant unmarked, skips disconnected tenant, respects 24h cooldown.

### Enterprise Compliance Suite (06 Jul 2026) — 100% green
Three concrete modules for enterprise/legal readiness.

1. **GDPR / DPDP Compliance Purge** — `DELETE /api/students/{id}/purge` (agency_owner only)
   - Snapshots hashed identifiers (email + phone → SHA-256 via `normalize.py`) BEFORE deletion
   - Buffers `remove` op to both `google_ads` + `meta_ads` with `pre_hashed_identifiers` attached, `trigger=compliance_purge`
   - Worker extended to honour `pre_hashed_identifiers` so remove-ops survive hard delete (no student lookup needed after purge)
   - Writes immutable audit record to `activity_logs` BEFORE the delete (survives the purge)
   - Hard-deletes from `students` + FK cleanup on `reminders`
   - Purge button surfaced on `/students/:id` for owner only, with "type PURGE to confirm" prompt
2. **Counsellor Data Isolation (strict RBAC)**
   - `student_query_filter(user)` — same as `tenant_filter` for owners/managers/staff, but adds `{assigned_to: user.id}` for counsellors
   - Applied to 13 student-record endpoints: list/get/update/delete/purge, kanban_move, ai_counsellor, whatsapp, email, reminder-create, recovery-score, reroute-recommendations, reroute-message, recovery-queue
   - Non-owned reads return **404 (not 403)** — deliberately hides record existence to prevent tenant enumeration
   - Frontend hides `Import CSV` button on `/students` from non-owners; hides Purge button from non-owners on `/students/:id`
3. **Audit Trail UI** — `/settings/audit-logs` (agency_owner only)
   - `GET /api/audit-logs?page=&per_page=&action=&target_type=` — paginated (per_page clamped 10-100), filterable
   - Instrumented events: `student.purged`, `student.segment_changed`, `student.stage_changed`, `integration.sync_backlog_triggered`, `integration.google_ads.configured`, `integration.google_ads.disconnected`
   - Frontend: `AuditLogs.jsx` — clean datatable, prev/next pagination, action + target filters, action-specific meta rendering (segment `from→to`, purge details with hashed indicator, sync counts, provider list)
   - Nav entry `Audit Logs` (ShieldCheck icon) in Layout — owner-only
4. **DB additions**
   - `activity_logs` collection: `tenant_recent(tenant_id, at desc)` + `tenant_action(tenant_id, action)` indexes
5. **Log-redaction hardening** — purge stores hashed-presence booleans only in `activity_logs.meta`. Raw email/phone/hash NEVER persisted to audit trail.
6. **Testing: 17 new enterprise tests + 99 prior = 116 total.** Coverage: counsellor scope (list, get, put, kanban, delete, recovery-queue), owner-can-purge, purge buffers pre-hashed to both providers, purge writes audit log, purge blocked for counsellor/manager, audit endpoint owner-only, pagination clamping, action filter, stage-change auto-log.

### File uploader (S3-style signed URLs) shipped (08 Jul 2026)

* **`services/storage.py`** — `StorageDriver` Protocol + `LocalDiskDriver` implementation. Files at `/app/backend/uploads/{tenant_id}/{yyyy}/{mm}/{uuid}-{safe_name}`. HMAC-signed short-lived tokens (op-bound: `put` or `get`). Upload TTL 15 min · Download TTL 6 h.
* **`routes/uploads.py`** — `POST /students/{id}/documents/presign`, `PUT /files/upload?token=`, `GET /files/download?token=`. Same contract as S3 pre-signed URLs; env `STORAGE_DRIVER=s3|r2` will hot-swap the driver without route changes.
* **Enforced:** 25 MB size cap · content-type allow-list (PDF/JPG/PNG/WEBP/DOCX/XLSX) · tenant-prefix check on object_key at attach time · counsellor RBAC 404-scoped on presign.
* **Compliance:** document delete now cascades to `driver.delete_object()` — verified in pytest.
* **Frontend:** `StudentDocuments.jsx` rewritten with tab switcher — `Upload file` (native picker + XHR progress bar) vs `Paste cloud link` (legacy URL-manifest flow). Signed download URL is auto-generated server-side on attach; docs list shows an `Uploaded` badge for internal-storage rows.
* **Testing:** 11 new pytest cases → **156/156 backend green** (was 145). Frontend E2E iteration_23 → **100% pass**, 7/7 scenarios, 0 console errors, 0 4xx/5xx.

### Stripe billing shipped (08 Jul 2026)

* **Claimable Stripe sandbox provisioned** (India account, tax_mode = `diy` — Stripe Tax isn't supported for IN accounts).
* Two products live: `erp_pro_monthly` (₹5,900/mo) · `erp_scale_monthly` (₹19,900/mo). Free = signup default, not a Stripe product.
* Backend: `models/billing.py`, `services/billing.py`, `routes/billing.py` — 7 endpoints (plans, state, checkout, unauth status polling, signed webhook).
* Plan caps enforced with **HTTP 402** on `POST /api/students` and `POST /api/team/users`; CSV import skips extra rows once cap is reached.
* Signup now writes `tenants.plan="free"` + zeroed `tenants.billing.*` sub-doc.
* Webhook handles `checkout.session.completed`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.payment_failed` — keeps `tenants.plan` in sync automatically. Signature-verified via `STRIPE_WEBHOOK_SECRET`.
* Inline status reconciliation on `GET /api/payments/status/{session_id}` as webhook-lag fallback.
* Frontend `/settings/billing` — 3-card layout with data-testids for every element, sonner toasts on success/cancel, 20s poll after success.
* Left-nav `Billing` link (owner + manager only).
* **Tests:** 7 new pytest cases → 145/145 total green. Frontend E2E iteration_22 → 100% pass, 6/6 checks, 0 console errors, 0 4xx/5xx.
* **Onboarding URL for going live:** `STRIPE_ONBOARDING_URL` in `backend/.env` — one click to claim the sandbox and switch to real payments.

### Server.py refactor complete (08 Jul 2026)
* Backlog item: split monolithic `server.py` (2753 lines) into `/core`, `/models`, `/services`, `/routes`.
* Result: `server.py` = **87 lines** (thin FastAPI entry point). 30 focused modules.
  - `core/` — db, config, security, tenancy, logger (5 files, 208 lines total)
  - `models/` — 10 Pydantic request/response modules (259 lines)
  - `services/` — dedup, routing, otp, ai, reroute (5 files, 523 lines)
  - `routes/` — 17 router modules (~1780 lines): auth, otp, students, documents, reminders, messaging, team, routing, ai, reroute, admin, analytics, recovery, audit, kb, public, health
* Integrations code (`integrations/google_ads/*`, `integrations/meta_ads/*`) unchanged — `server.py` re-exports `db`, `require_roles`, `log_activity`, `tenant_filter`, `student_query_filter` from `core.*` so the `from server import …` imports in `integrations/*/routes.py` still work.
* **138/138 pytest cases green** (post-refactor). Backend restarts cleanly. Both Google + Meta workers online.
* **Frontend regression smoke** (iteration_21): 100% pass — 6/6 checks, 0 console errors, 0 5xx across owner + counsellor walks. Every URL the SPA exercises still returns 2xx.

## Next Action Items
1. **P1 — Meta Ads OAuth production wiring**: `META_OAUTH_CLIENT_ID` / `_SECRET` are `CHANGE_ME` placeholders. Register a Meta Business app + activate Marketing API to reach connected state end-to-end (worker already ships).
2. **P2 — Stripe billing per agency**: Subscription plans (Free/Pro/Scale), Checkout, Super Admin MRR dashboard.
3. **Refactor (deferred)**: split `/app/backend/server.py` (~2500 lines) into `/app/backend/routes`, `/app/backend/models`, `/app/backend/services`.

### Student Dedup + Documents + Meta Ads (06 Jul 2026) — 100% green
Closes the P1 items after Enterprise Compliance.

1. **Student Deduplication** — `find_duplicate_student(tenant_id, email, phone)` in `server.py`. Normalizes email (lowercase strip) and phone (strip punctuation; compares last-10-digit tail to catch `+91 98…` vs `98…`).
   - `POST /api/students` → **409 Conflict** with `{code: duplicate_student, existing: {…}}` payload
   - `POST /api/students/import` → **200** with `{created, duplicates, errors[]}` — duplicate rows are counted, others still create
   - `POST /api/public/leads/{slug}` → **200** with `{duplicate: true, id: <existing_id>}` — keeps public forms simple, records a timeline event on the existing student.
2. **Student Documents** — new `students.documents[]` sub-array + 4 endpoints
   - `GET /api/students/{id}/documents`
   - `POST /api/students/{id}/documents` (file_name, storage_url, doc_type ∈ {passport, transcript, sop, lor, financial, test_score, offer_letter, visa, other}, notes)
   - `PUT /api/students/{id}/documents/{doc_id}` (verification_status ∈ {pending, verified, rejected}, file_name, notes)
   - `DELETE /api/students/{id}/documents/{doc_id}`
   - All wrapped under `student_query_filter(user)` — counsellors can only touch documents on students they own.
   - `activity_logs` entries emitted on add/verify/reject/delete for auditability.
   - Frontend: `/app/frontend/src/components/StudentDocuments.jsx` — dossier UI with add-form, per-doc status pill, Verify / Reject / Trash actions. Mounted on `/students/:id` between Reroute Recommendations and Follow-up reminder.
3. **Meta Ads Integration** — full mirror of Google Ads architecture
   - Backend module `/app/backend/integrations/meta_ads/` (oauth, datamanager, worker, routes) — reuses shared TokenVault under `provider="meta_ads"`.
   - 7 routes under `/api/integrations/meta/*`: status, connect, callback, config, validate, disconnect, jobs
   - Long-lived (60-day) access token model; `code 190` → `AUTH_TERMINAL` → tenant flipped to `reauth_required` + credential wiped + revoke best-effort
   - `google_ads/triggers.py` extended: `_connected_providers()` returns list of connected providers per tenant so segment-change buffers to **both** google_ads and meta_ads independently.
   - Both workers filter by `provider` on `sync_buffer.find` and `audience_sync_jobs.find_one_and_update` so they never steal each other's jobs.
   - `init_db.py` backfills `tenants.integrations.meta_ads` default sub-doc.
   - Frontend: `Settings.jsx` MetaAdsCard is now a fully interactive component with 5 states (disconnected, connected_pending_config, connected, reauth_required, error) — mirror of GoogleAdsCard.
4. **Testing** — 22 new tests + 116 prior = **138/138 total suite green** (run serially with `-n 0`).
   - `test_student_dedup.py` (4): email collision → 409, phone-tail collision → 409, CSV counts duplicates, webhook returns duplicate=true + existing id.
   - `test_student_documents.py` (3): full add/verify/delete lifecycle, invalid URL 400, missing student 404.
   - `test_meta_ads.py` (5): status hydrates default, connect returns URL, config rejects when disconnected, trigger buffers to both providers when both connected, disconnect idempotent.
5. **Frontend E2E** (iteration_17) — 100% pass, 0 console errors, 0 5xx, Documents + Meta card + regression across 9 routes.

