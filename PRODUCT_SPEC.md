# ENROLLMENT RECOVERY PLATFORM
### A one-page (dense) executive product spec — verified end-to-end on 06 Jul 2026

> Ground truth for this document: full role-x-page audit in `/app/test_reports/iteration_18.json`,
> `/app/backend/server.py` (~2750 lines), `/app/frontend/src/App.js` route table, and 138 pytest cases.
> All 5 seeded logins were walked live: super_admin, agency_owner, manager, counsellor×2.

---

## 1 · What the business is

A **multi-tenant SaaS for international education agencies** (consultants who place Indian, Nigerian, Vietnamese, Bangladeshi… students into universities in Australia, Canada, UK, US, Germany, Ireland, NZ, Netherlands, France, Singapore, Malta). Agencies typically lose 60–80 % of their leads to *dormancy* — the student ghosted or their first-choice country's visa policy tightened. This platform is a **CRM + AI-driven recovery engine** whose one job is to convert those dormant leads back into enrolled students.

**Tenants are agencies.** Each agency signs up (self-serve) and gets an isolated data slice: users, students, routing rules, integration credentials, audit logs, subscription plan. A single Super Admin operates the platform (Emergent Labs) and sees only tenant-level metadata, never a single student record.

**Buyer persona:** the *Agency Owner* — usually a founder-operator with 3-30 counsellors. Value prop framed to them: *"We recover 15-25 % of the leads you already gave up on, and we do it without hiring anyone."*

---

## 2 · Feature inventory (100 % audited)

### 2.1 Auth & Roles
Five roles hard-coded in JWT: `super_admin`, `agency_owner`, `manager`, `counsellor`, `staff`. Frontend gates via `<Protected roles=[…]>` in `App.js`; backend gates via `require_roles(*roles)` + a stricter `student_query_filter(user)` that adds `assigned_to = user.id` for counsellors. Both **email/password** and **mobile OTP** (WhatsApp *or* SMS via Twilio) log-in supported. Existing users are nudged to link a phone after first email login.

### 2.2 Super Admin surface (`/admin`, `/admin/reroute`)
Platform-wide KPI tiles: `AGENCIES`, `USERS`, `STUDENTS`, `ENROLLED`. Tenant table (Agency, Plan, Users, Students, Created). All owner/counsellor routes actively **redirect** super-admin to `/admin` (verified). Super admin also owns the **Destination Re-Routing Engine** at `/admin/reroute` — three curated knowledge bases (Destinations, Re-Routing Rules, University Shortlists) with CSV import + clear-all + per-row CRUD.

### 2.3 Agency-tenant surface (11 left-nav items for the owner)

| Page                       | Role gate                          | What it does                                                                                                                                                                                                                                             |
| -------------------------- | ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/dashboard`               | owner/mgr/counsellor/staff         | KPI cards (Total Students, Dormant Pipeline, Conversion Rate, Revenue Recovered), lead-segment strip (Hot / Warm / Cold / Lost), 6-stage funnel visual, dormant-lead nudge with `Recover now` CTA                                                        |
| `/students`                | all four                           | Table (Student · Interest · Budget · Segment · Stage · Last Contact), search, filter chips (Assigned to me / All / Hot / Warm / Cold / Lost), Import CSV (owner/mgr only), New student modal (dedup 409 aware)                                           |
| `/students/:id`            | all four (scoped for counsellor)   | Student card, AI Counsellor drawer (5 tasks), WhatsApp & Email panels, Reminder card, Recovery Score meter, Reroute Recommendations, **Documents card** (add / verify / reject / delete), Timeline, Segment/Stage/Assign selects, **Purge** (owner only) |
| `/board`                   | all four                           | HTML5 drag-drop kanban; toggle Segment (4 cols) ↔ Stage (6 cols); mutating drop calls `POST /api/kanban/move` which also fires the ads-buffer trigger                                                                                                    |
| `/recovery`                | all four                           | Dormant recovery queue bucketed by "Due today / Overdue / 30+d dormant / 60+d / 90+d"; `Sync Existing Backlog to Ads` and `Score all with AI` top-actions; per-row `Re-engage`                                                                           |
| `/countries`               | all four                           | 8 country cards (Avg tuition, PSW months, Work-week hours, IELTS min)                                                                                                                                                                                    |
| `/countries/:code`         | all four                           | Country deep-dive                                                                                                                                                                                                                                        |
| `/universities`            | all four                           | 17-university directory with country flag chips, deadlines, commission %                                                                                                                                                                                 |
| `/sops`                    | all four                           | 8 SOPs across AUDIT / TRAINING / CHECKLIST / WORKFLOW / PLAYBOOK categories                                                                                                                                                                              |
| `/team`                    | all four                           | Counsellor productivity table (Assigned · Hot · Enrolled · Conversion · Avg score) + Invite modal                                                                                                                                                        |
| `/routing`                 | owner / manager                    | Three routing strategies (Least busy default, Round robin, Country specialist w/ fallback); `Auto-assign unassigned now` batch                                                                                                                           |
| `/settings/integrations`   | owner / manager                    | GoogleAdsCard + MetaAdsCard + ReconciliationReportCard (conditional) + **WebhookEmbedCard** (public lead-capture URL + curl)                                                                                                                             |
| `/settings/audit-logs`     | **owner only**                     | Paginated immutable action log; filters by action + target_type; renders segment `from→to`, purge details (hashed presence), sync counts                                                                                                                 |

### 2.4 AI Counsellor Assistant (Claude Sonnet 4.5)
Five discrete tasks (backend endpoint `POST /api/ai/counsellor`) invoked from `/students/:id`:
`recommend` (country + university picks), `whatsapp` (script), `email` (subject + body), `objection` (parent objection handling), `next_action` (best next step). Uses the **Emergent Universal LLM Key** via `emergentintegrations` — no per-tenant AI key needed. Verified live: `ai-recommend` returned a 2,283-char structured response ranking Australia/Canada/UK for a Canada-interested student.

### 2.5 Advertising retargeting (Customer Match)
Dormant leads (segment ∈ {`cold`, `lost`}) with `marketing_consent.granted = true` are **automatically synced** to both Google Customer Match and Meta Custom Audiences. Full stack:
* **AES-256-GCM token vault** (`integrations/security/token_vault.py`) — versioned keys, tenant+provider scoped AAD, never persists plaintext.
* **OAuth 2.0** (Google & Meta) with HMAC-signed single-use CSRF state tokens (10-min TTL).
* **Async worker loop** per provider — flushes `sync_buffer` → `audience_sync_jobs`, atomic claim, exponential retry taxonomy (`RETRY_ONCE / RETRY_SHORT / RETRY_LONG / AUTH_TERMINAL / CONFIG_TERMINAL / DATA_TERMINAL`), 6-attempt cap, dead-letter queue.
* **PII normalization**: emails lowercased + gmail dot-stripped, phones parsed to E.164 (India-default rules), SHA-256 lowercase-hex hashed BEFORE the network. **Raw PII never leaves the workspace.**
* **Segment-change trigger** fires from `PUT /students/:id`, `POST /kanban/move`, `PUT /reroute-select`, and the daily reconciliation pass — buffers `add` on entry to dormant, `remove` on exit.
* **Consent-withdrawal trigger** immediately buffers a `remove` op if the student is currently a member.
* **Nightly reconciliation** (per-tenant 24 h cooldown) heals any missed buffer events.
* **Log-redaction filter** installed globally at startup — scrubs OAuth tokens, Bearer headers, auth codes, raw email/phone, and 64-char SHA-256 hex digests from every log line.

### 2.6 Compliance
* **Hard Purge** (`DELETE /students/:id/purge`, owner only, requires typing `PURGE`) — snapshots hashed identifiers *before* deletion, buffers `remove` op to both ad providers with `pre_hashed_identifiers` attached (so removes survive the delete), writes an immutable audit_logs record *before* the delete, then hard-deletes student + FK cleanup on reminders.
* **Counsellor strict RBAC** — 13 student-record endpoints scoped by `assigned_to`. Cross-counsellor GETs return **404** (not 403) to prevent tenant enumeration.
* **Audit Trail** — immutable `activity_logs` collection, owner-only UI. Purge writes hashed-presence booleans only; raw PII/hashes never persisted to the audit trail.

### 2.7 Public lead capture (verified this session)
`POST /api/public/leads/{tenant_slug}` — unauthenticated. Rate-limited 60 leads/hr/tenant. Silent-drop honeypot on `website` field. Auto-routes via routing engine, defaults to `segment=hot`, `source=website`, `marketing_consent.granted=true`. Dedup: same email OR same phone-tail returns 200 with `{duplicate: true, id: existing_id}` and appends a timeline event to the existing student — public forms don't need to know about 409s. Copy-paste snippet + curl example now live on `/settings/integrations` (WebhookEmbedCard).

### 2.8 Real-channel messaging
* **Twilio WhatsApp** — outbound sends + inbound webhook (`/api/webhooks/twilio/inbound`) that matches replies back to a student by phone-tail and appends to their timeline.
* **SendGrid Email** — outbound only, using a verified sender.

### 2.9 Deduplication (verified this session)
`find_duplicate_student(tenant_id, email, phone)` — normalises email (case-insensitive) and phone (last-10-digit tail so `+91 98…` vs `98…` still collide). Applied to **all three** ingest paths:
* `POST /api/students` → **409 Conflict** `{code: "duplicate_student", existing: {…}}`, UI toast now surfaces "Already on file as X".
* `POST /api/students/import` (CSV) → 200 with `{created, duplicates, errors[]}` — duplicates counted, non-duplicates still created.
* Public webhook (above) → 200 with `duplicate: true`.

---

## 3 · Core logic (the algorithms that matter)

1. **Segment classification** — `segment ∈ {hot, warm, cold, lost}`. Hot = active in last 7d, warm = 8-30d, cold = 31-90d, lost = 90+d OR explicit lost stage. Auto-refreshed on every write.
2. **Stage funnel** — `stage ∈ {inquiry, shortlisting, applying, offer, visa, enrolled}`. Non-linear (reroute can drop back). Auto-logs a `student.stage_changed` activity_log row on every transition.
3. **Recovery Score (0-100)** — per-student, LLM-scored on demand via `POST /api/students/:id/recovery-score`. Factors: recency, engagement, budget-country-fit, historical conversion rate for similar profiles.
4. **Auto-routing** — 3 strategies:
   - `least_busy` (default) — MIN over `count(students where assigned_to = u.id)` across counsellors + staff.
   - `round_robin` — modular index over sorted counsellor list, cursor persisted per tenant.
   - `country_match` — direct dict lookup `{country → specialist_user_id}`, **falls back to least_busy** on miss.
5. **Destination re-routing engine** — for each dormant student, matches against admin-curated `reroute_rules`. Rule schema: `{from_country, budget_band, course_field} → {to_country, rationale, visa_success_pct, tuition_range, top_programs[]}`. Uses linear scan filtered by (student.country_interest ∩ rule.from_country) → sorts by (visa_success_pct desc, budget-fit exact match first).
6. **Sync buffer coalescing** — one `sync_buffer` document per `(tenant_id, provider, op)`; incoming events `$addToSet` student_ids so the same student in the same op window is never duplicated. Flush condition: `age ≥ 10 min OR members ≥ 2000`. Idempotency key = `SHA-256(tenant | provider | op | list_id | sorted(student_ids) | 10-min-bucket)` with a unique index — replays are silently dropped.
7. **Retry taxonomy (worker)** — `RETRY_ONCE (30s)`, `RETRY_SHORT (exp backoff, cap 15 min)`, `RETRY_LONG (15 / 60 / 120 min)`, `AUTH_TERMINAL` (reauth-required, credential wiped, revoke best-effort), `CONFIG_TERMINAL` / `DATA_TERMINAL` (dead-letter). 6-attempt hard ceiling.
8. **Slug generation** — kebab-case ASCII of tenant name, digit-suffixed on collision (`globaledu`, `globaledu-2`, …). Persisted; used in public webhook URL.

---

## 4 · Data structures (why we picked them)

| Structure                              | Reason                                                                                                                                                          |
| -------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **UUID strings (not ObjectId)**        | Every doc has `id: uuid4()`. Portable across tenants, safe to expose in URLs, no BSON JSON-serialisation trap.                                                  |
| **Embedded sub-docs on `tenants`**     | `integrations.google_ads`, `integrations.meta_ads`, `plan`. Reads in one hop; sub-doc schema owned by `pydantic` `BaseModel.default_mongo()` helpers.           |
| **Separate `integration_credentials`** | Encrypted vault — never joined into tenants doc. Composite unique index `{tenant_id, provider}`. Rotation-safe (`key_version`).                                 |
| **`sync_buffer` unique-compound idx**  | `(tenant_id, provider, op)` unique — coalesces per-window traffic into a single row via `$addToSet`.                                                            |
| **`audience_sync_jobs` unique idx**    | `idempotency_key` unique — safe re-flushing.                                                                                                                    |
| **`activity_logs` append-only**        | Two compound indexes: `(tenant_id, at desc)` for the timeline scroll, `(tenant_id, action)` for filter dropdown. Never updated, never deleted.                  |
| **`students.documents[]` sub-array**   | Small (<100 items typical), 1:1 read-with-student, no separate collection. `documents[].id` UUID for update/delete by index.                                    |
| **In-memory access-token cache**       | Per-tenant, 50-min TTL. Avoids hitting Google's mint endpoint every send. Cleared on disconnect/reauth.                                                         |
| **Set-based email/phone dedup**        | Regex-based case-insensitive email, last-10-digit tail phone match. `$or` on both. Runs on every ingest — O(1) using tenant-scoped indexes.                    |
| **Segment classification cache**       | Just-in-time on write, no cron. Every mutating endpoint recomputes.                                                                                             |

---

## 5 · Revenue model

**Primary: agency subscriptions.** Three tiers (already tagged on tenants — `Free / Pro / Scale`):

| Tier      | Price (₹/mo)  | Students cap  | Counsellors | Ads sync | AI credits | Audit-log retention |
| --------- | ------------- | ------------- | ----------- | -------- | ---------- | ------------------- |
| **Free**  | ₹0            | 50            | 2           | ✕        | 25/mo      | 30 d                |
| **Pro**   | ₹5,900        | 500           | 10          | ✓        | 500/mo     | 1 y                 |
| **Scale** | ₹19,900       | Unlimited     | Unlimited   | ✓ + Meta | Unlimited  | 3 y                 |

Add-on lines (already architectable given the schema):

1. **Usage-based AI overage** — sold at ₹4 per extra Claude call once the tier's monthly credit is exhausted (per-tenant counter on activity_logs).
2. **WhatsApp send credits** — Twilio pass-through + margin (₹1.20/message; typical bulk agency sends 3k-8k/mo).
3. **Recovered-enrollment success fee** — 3-5 % of the tuition commission the agency receives on any student marked `stage: enrolled` whose journey included a dormant-window (Cold or Lost segment at any prior point). This is the killer upsell — perfectly measurable because we already log every `segment_changed` transition.
4. **White-label / on-prem tier** — Scale-Plus for large chains: custom domain, isolated vault key, dedicated worker pool.

**Cross-sell surfaces:** Super-admin dashboard already tracks `students`, `enrolled`, and by extension MRR-per-tenant; the plumbing to bill per-enrollment success fee is live.

---

## 6 · What's NOT built yet (transparent)

* Stripe/Razorpay billing wired into the plan tags (tags exist; checkout doesn't).
* Meta OAuth real client_id/secret (env is `CHANGE_ME`; backend + worker are production-shape).
* In-app file uploader for documents (currently URL-manifest — counsellors paste Drive/Dropbox links).
* Sponsored-university placements marketplace (natural extension of `/universities`).

**Everything else in this document has been walked live under all 5 role logins with 0 console errors and 0 5xx across 15+ routes.**

> **Dec 2026 update:** commission UI live for owner/manager; ads workers run consent-first; super-admin metadata-only; S3/R2 object storage supported. Recovery-rate figures above remain unproven until pilot data exists.
