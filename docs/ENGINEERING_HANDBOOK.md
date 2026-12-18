# Enrollment Recovery Platform
## Engineering Handbook v1.0
**Owner:** Platform Engineering · **Last updated:** 06 Jul 2026 · **Audience:** engineers, on-call, code reviewers

---

## 0 · Read this first

This document is the operating manual for engineers landing in the Enrollment Recovery Platform codebase. If you can't find something here, grep it — the code is the source of truth.

**Golden rules**

1. **Tenants are UUID strings.** Never assume ObjectId. Never leak `_id` across the API boundary.
2. **Every write path must be tenant-scoped.** If you write a new endpoint and don't call `tenant_filter(user)` or `student_query_filter(user)`, you have introduced a cross-tenant data leak.
3. **Counsellors are further scoped.** `student_query_filter(user)` adds `assigned_to = user.id` for role=`counsellor`. Do not bypass this. Cross-counsellor GETs must return **404**, never 403 (prevents tenant enumeration).
4. **Raw PII must never enter a log line or a third-party payload.** Emails/phones are lowercased + normalized then SHA-256 hashed BEFORE the network. The global log-redaction filter is a defence in depth, not a licence.
5. **Third-party integrations only via `integration_playbook_expert_v2`.** No exceptions for auth, LLMs, payments, or ad platforms.
6. **Run pytest serially.** `-n 0`. The suite shares a real Mongo; xdist parallel = flakes.

---

## 1 · System topology

```
┌──────────────────┐    HTTPS     ┌──────────────────┐   Motor    ┌──────────┐
│ React 19 (Vite)  │ ───────────► │ FastAPI (uvicorn)│ ─────────► │ MongoDB  │
│ shadcn/ui + Tw   │              │  supervisor      │            │ (Motor)  │
└──────────────────┘              └────────┬─────────┘            └──────────┘
   REACT_APP_BACKEND_URL                   │
                                           │ asyncio.create_task
                                           ▼
                          ┌──────────────────────────────────┐
                          │ google_ads.worker  meta_ads.worker│
                          │  ─ flusher  ─ tick  ─ reconciler  │
                          └──────────────────────────────────┘
```

* **Frontend port 3000** (supervisor-managed). All API calls go through `REACT_APP_BACKEND_URL`. Ingress routes `/api/*` → `:8001`, everything else → `:3000`.
* **Backend port 8001.** Uvicorn+FastAPI, hot-reload on. **Never start uvicorn directly** — supervisor owns it.
* **Mongo** local. `MONGO_URL` + `DB_NAME` from `backend/.env`. Do not rename these keys.
* **No Redis, no Kafka.** All queues are Mongo collections. This is intentional (single-region, single-tenant per document, sub-30k jobs/day expected). Revisit at 500 tenants.

---

## 2 · Repository map

```
/app
├─ backend/
│  ├─ server.py                 ~2750 lines. All CRM endpoints. TO BE SPLIT (see §14).
│  ├─ seed.py                   Deterministic demo tenant + users + students.
│  ├─ pytest.ini                addopts=-n 2 --dist loadscope  ← override to -n 0 locally
│  ├─ requirements.txt          Only update via `pip freeze`, never hand-edit.
│  ├─ tests/                    138 pytest cases (11 files).
│  └─ integrations/
│     ├─ init_db.py             Idempotent index + sub-doc bootstrap. Runs on startup.
│     ├─ models.py              Pydantic sub-doc models with `.default_mongo()` helpers.
│     ├─ security/token_vault.py  AES-256-GCM. Versioned keys, tenant+provider AAD.
│     ├─ google_ads/            oauth · datamanager · worker · triggers · reconciliation · log_redaction · routes · normalize
│     └─ meta_ads/              oauth · datamanager · worker · routes  (mirror of google_ads)
├─ frontend/
│  ├─ src/App.js                Route table. Role-gated with <Protected roles=[…]>.
│  ├─ src/lib/api.js            axios instance. Reads REACT_APP_BACKEND_URL, attaches JWT.
│  ├─ src/pages/                One file per route (Dashboard, Students, StudentDetail, Board, Recovery, …).
│  └─ src/components/           Shared building blocks. ReconciliationReportCard, WebhookEmbedCard, StudentDocuments, RerouteRecommendations, Layout, sonner Toaster.
├─ memory/
│  ├─ PRD.md                    Living product spec. Update on `finish`.
│  ├─ CHANGELOG.md              Append-only.
│  └─ test_credentials.md       Source of truth for testing agent logins.
└─ PRODUCT_SPEC.md              Executive one-pager. Regenerate from PRD.md on release.
```

---

## 3 · Environment contract

**Backend `.env`** (do not delete keys, do not add comments):

| Key                          | Purpose                                                       |
| ---------------------------- | ------------------------------------------------------------- |
| `MONGO_URL`, `DB_NAME`       | Motor client. Protected.                                      |
| `JWT_SECRET`                 | HS256 signing key.                                            |
| `EMERGENT_LLM_KEY`           | Universal LLM key for Claude/GPT/Gemini via emergentintegrations. |
| `TWILIO_*`, `SENDGRID_*`     | Real integrations. See `/settings/integrations` UI for status.|
| `STATE_SIGNING_KEY`          | 32-byte hex. HMAC for OAuth state (both Google + Meta share). |
| `TOKEN_ENC_KEYS`             | JSON `{"1":"<64-hex>", "2":"<64-hex>"}`. Vault key versions.  |
| `TOKEN_ENC_KEY_ACTIVE`       | Which version to encrypt new writes with. Old versions still decrypt. |
| `GOOGLE_OAUTH_*`             | Client id/secret/redirect_uri for Customer Match OAuth.       |
| `META_OAUTH_*`               | Same for Meta Custom Audiences.                               |
| `FRONTEND_ORIGIN`            | Used by OAuth callback redirect. No trailing slash.           |

**Frontend `.env`** protected: `REACT_APP_BACKEND_URL` (external HTTPS URL, not localhost).

**Rotation drill for `TOKEN_ENC_KEYS`**

1. Add a new key version. `TOKEN_ENC_KEYS='{"1":"old…","2":"new…"}'`.
2. Flip `TOKEN_ENC_KEY_ACTIVE=2`. Restart backend.
3. New encrypts write with v2; existing rows still decrypt via v1.
4. (Optional) Run `vault.rotate_all(db)` — re-encrypts every `integration_credentials` row under v2. Bumps `rotated_at`.
5. Remove v1 from the env only after step 4 confirms zero v1 rows.

---

## 4 · Auth flow

* `POST /api/auth/register` — creates tenant + agency_owner in one call. Slug generated kebab-case with numeric suffix on collision.
* `POST /api/auth/login` — email/password → JWT `{sub, tenant_id, role, exp}`.
* `POST /api/auth/otp/request` + `POST /api/auth/otp/verify` — WhatsApp/SMS OTP via Twilio. Rate-limited by phone.
* `HTTPBearer` guard on every private route. Missing token → **403** (FastAPI default). Invalid/expired → **401**.
* `get_current_user()` → `require_roles(*roles)` → your endpoint body.
* Counsellors additionally get `student_query_filter(user)` applied to any student-related query.

---

## 5 · Data model (Mongo collections)

| Collection                   | Key indexes                                                                                                | Notes |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------- | ----- |
| `tenants`                    | `id` unique · `slug` unique                                                                                | Embeds `integrations.{google_ads,meta_ads}` sub-docs |
| `users`                      | `id` unique · `(tenant_id, email)` unique                                                                  | `password_hash` bcrypt · `role` string enum |
| `students`                   | `id` unique · `(tenant_id, updated_at desc)` · `(tenant_id, assigned_to)` · `(tenant_id, segment)`         | Documents live in `documents[]` sub-array |
| `reminders`                  | `(tenant_id, due_at)`                                                                                      | FK cleanup on student delete |
| `activity_logs`              | `(tenant_id, at desc)` · `(tenant_id, action)`                                                             | Append-only. Never updated. |
| `integration_credentials`    | `(tenant_id, provider)` unique                                                                             | Encrypted vault rows. Never join into tenants doc. |
| `oauth_states`               | `nonce` unique · TTL 10 min                                                                                | HMAC-signed single-use CSRF tokens |
| `sync_buffer`                | `(tenant_id, provider, op)` unique · `created_at`                                                          | `$addToSet` student_ids per window |
| `audience_sync_jobs`         | `idempotency_key` unique · `(status, next_attempt_at)` · `(tenant_id, provider, created_at desc)`          | Durable worker queue |
| `reconciliation_runs`        | `(tenant_id, provider, run_timestamp desc)`                                                                | Nightly heal, 24h cooldown |
| `routing_rules`              | `tenant_id` unique                                                                                         | One rule doc per tenant |
| `countries`, `universities`, `sops`, `reroute_rules`, `university_shortlists` | Admin-curated knowledge bases                                             | Super-admin managed |

**Doc conventions**
* Every collection uses `id: uuid4()` — NEVER return `_id`.
* All timestamps ISO-8601 strings via `now_iso()`. Store `datetime.now(timezone.utc)` only for TTL-indexed fields (Mongo needs BSON date for TTL).
* Segment/stage are lowercase string enums. Do not introduce enum classes — Python `Literal[...]` inside Pydantic is enough.

---

## 6 · API surface

**Prefix rule.** Every private route lives under `/api/*` (proxied to :8001 by ingress). Public webhook is `/api/public/leads/{slug}`. Two integration routers are mounted outside the main `api` router but still under `/api/`:

```
/api/auth/*                     login, otp, register, me
/api/students, /api/students/*  crud + kanban/move + purge + documents subresource
/api/reminders, /api/tasks      counsellor productivity
/api/ai/counsellor              Claude Sonnet 4.5 via Emergent LLM key
/api/routing, /api/team         auto-routing rules and counsellor list
/api/reroute-*                  reroute recommendations + selection
/api/whatsapp, /api/email       Twilio + SendGrid outbound
/api/webhooks/twilio/inbound    Twilio inbound WhatsApp/SMS ← public
/api/public/leads/{slug}        Website lead capture ← public
/api/integrations/webhook-embed slug + example curl
/api/integrations/google/*      OAuth + config + validate + disconnect + jobs
/api/integrations/meta/*        Mirror of Google
/api/audit-logs                 owner only
/api/superadmin/*               super_admin only
```

**Error taxonomy**
* `400` bad request body / illegal state transition
* `401` invalid or expired JWT
* `403` valid JWT but insufficient role
* `404` resource not found *or counsellor asking about someone else's student*
* `409` duplicate — see §7
* `429` rate limited (public webhook, OTP request, OAuth connect)
* `503` third-party dependency missing config

---

## 7 · Deduplication algorithm

`find_duplicate_student(tenant_id, email, phone)` in `server.py`.

* **Email**: lowercase, strip; case-insensitive regex exact match.
* **Phone**: strip whitespace/dashes/parens; keep leading `+`. Compare literal + also `LAST-10-DIGITS-tail` regex so `+91 9876543210` collides with `9876543210` and `09876543210`.
* Both compared with a single `$or` query. `null`/empty identifier is ignored (never a false-positive on a partial record).

Applied to:
1. `POST /api/students` → **409** `{code:"duplicate_student", existing:{…}}`. Frontend surfaces "Already on file as {name}. Open their record instead.".
2. `POST /api/students/import` (CSV) → row counted in `{created, duplicates, errors[]}`. Non-duplicate rows still create.
3. `POST /api/public/leads/{slug}` → **200** `{duplicate:true, id:<existing>}` + timeline event on existing. Public forms don't need to teach webmasters about 409s.

---

## 8 · Ads-retargeting subsystem

**Providers wired:** `google_ads`, `meta_ads`. Add a new one by (a) new module under `integrations/{provider}/` mirroring the Google shape, (b) add the literal to `IntegrationProvider` in `integrations/models.py`, (c) add `MetaAdsIntegration`-style sub-doc, (d) extend `_connected_providers()` in `google_ads/triggers.py`.

**Trigger points** (see `google_ads/triggers.py`):
* `on_student_segment_change(db, student, old, new)` — fired from every write path that mutates `segment` (create, update, kanban move, reroute select, reconciliation).
* `on_consent_withdrawal(db, student)` — fired when `marketing_consent.granted` flips to `false`.

**Both trigger to every connected provider.** Buffer rows are provider-scoped so workers never steal each other's jobs.

**Worker loop** (`{provider}.worker.py`):

```
every WORKER_LOOP_INTERVAL_SECONDS (15s):
    flush_buffers()               # sync_buffer → audience_sync_jobs, coalesced by window
    for _ in range(5):
        worker_tick()              # claim one job, execute, apply retry policy
```

**Idempotency key** = `sha256(tenant | provider | op | list_id | sorted(student_ids) | floor(now/600))`. Unique index on `audience_sync_jobs.idempotency_key` silently drops replays.

**Retry taxonomy** (single source of truth in the datamanager's `_classify_or_raise`):

| Class              | Backoff                         | Terminal? |
| ------------------ | ------------------------------- | --------- |
| `RETRY_ONCE`       | 30 s                            | after 1 more retry |
| `RETRY_SHORT`      | 60 · 2^attempts, cap 15 min     | after 6 attempts |
| `RETRY_LONG`       | 15 · 60 · 120 min steps         | after 6 attempts |
| `AUTH_TERMINAL`    | —                               | tenant flipped to `reauth_required`; credential wiped; revoke best-effort |
| `CONFIG_TERMINAL`  | —                               | dead-letter (bad ad account, missing list) |
| `DATA_TERMINAL`    | —                               | dead-letter (bad payload shape) |

**Reconciliation** (nightly, 24h cooldown per tenant per provider) — walks Mongo for dormant/consented students, diffs against last-known member set, buffers add/remove ops to heal any missed triggers.

**Log redaction** installed globally at startup in `server.py`. Scrubs Bearer tokens, OAuth codes, raw emails/phones, and 64-char hex hashes from all `erp.integrations.*` loggers.

---

## 9 · Testing

**Where tests live.** `/app/backend/tests/`. **11 files, 138 cases**, all pytest.

**Run local:**

```bash
cd /app/backend
python -m pytest tests/ -q -n 0        # serial (required)
python -m pytest tests/test_meta_ads.py -q -n 0 -k "trigger"   # slice
```

**Kill stale __pycache__ before running** if you've refactored imports:

```bash
find /app/backend -type d -name __pycache__ -exec rm -rf {} +
```

**Never run xdist parallel.** The suite hits real Mongo and shares collections.

**Frontend tests.** No unit suite — we drive `testing_agent_v3_fork` for E2E browser assertions. Latest smoke: `/app/test_reports/iteration_20.json`.

**Adding a new endpoint:**

1. Write the endpoint in `server.py` or an integrations router.
2. Add a pytest file under `tests/`. Follow `test_student_documents.py` as the template (`requests`-based E2E hitting the live external URL).
3. Cover: 200 happy path, 401 no token, 403 wrong role, 404 wrong tenant, dedup/edge-case-specific behaviours.
4. Do NOT mock Mongo. Do NOT mock the LLM. Do NOT mock Twilio/SendGrid. Mock only outbound HTTP to Google/Meta (see `test_google_worker.py`).

---

## 10 · Frontend contract

* **All API calls go through `/app/frontend/src/lib/api.js`.** It attaches the JWT from `localStorage` and reads `REACT_APP_BACKEND_URL`. Do not `fetch()` directly.
* **Toasts:** `sonner` — `import { toast } from "sonner"`. `toast.success` / `toast.error` / `toast.info`.
* **Icons:** `lucide-react` only. No emoji, no FontAwesome unless the icon truly isn't in lucide.
* **Design tokens:** CSS variables in `frontend/src/index.css`. Colours use variables like `--brand`, `--canvas`, `--ink-900`, `--line`. Segment pills use `bg`/`color` inline from `STATUS_META` maps — keep tone parity.
* **data-testid on every interactive element.** Kebab-case, describes function not style. Tests break without them.
* **Routing:** `react-router-dom` v6. Role gates via `<Protected roles={["agency_owner","manager"]}>`. Counsellor pages must always render *something* — never a blank screen when the scope filter returns 0 rows.

---

## 11 · Deployment (Kubernetes ingress-managed preview)

* `supervisorctl restart backend | frontend` — only after `.env` changes or dependency installs. Otherwise hot-reload handles it.
* Frontend build is served static via supervisor + a Node proxy. Do not edit `craco.config.js` / `package.json` scripts.
* `pip install` MUST be followed by `pip freeze > /app/backend/requirements.txt`. Never hand-edit requirements.txt.
* Frontend deps: `yarn add <pkg>` — never `npm install`. Do not hand-edit `package.json`.

**Common startup failures**

| Symptom                                                       | Diagnosis                                                    |
| ------------------------------------------------------------- | ------------------------------------------------------------ |
| `ModuleNotFoundError` on boot                                 | `pip install` was run but the process didn't restart.        |
| Backend up, `/api/*` returns 502                              | Ingress cache. `supervisorctl restart backend` and wait 5 s. |
| Vault errors on OAuth callback                                | `TOKEN_ENC_KEYS` malformed JSON or missing `TOKEN_ENC_KEY_ACTIVE`. |
| `unknown option: -n` on pytest                                | Missing `pytest-xdist` — but we still run `-n 0` so this only matters if you delete pytest-xdist from requirements.txt. |
| 429 on Meta connect endpoint after a few tries                | Rate limiter — 10 connect attempts / hour / tenant. Sleep it off. |

---

## 12 · On-call playbook

**Dead letter queue non-empty**

```
db.audience_sync_jobs.find({status:"dead_letter"}).limit(20)
```

Inspect `last_error.code`:
* `META_LIST_NOT_FOUND` / `META_PERMISSION_DENIED` → ping the tenant owner to fix ad account setup.
* `INVALID_ARGUMENT` (Google) → likely a schema mismatch after Google API version bump. Escalate.

**Worker not draining**

Check the logs for `google_ads worker background loop` / `meta_ads worker background loop` startup lines. If missing → the workers didn't start. Force restart backend.

**Reauth storm**

Multiple tenants flip to `reauth_required` simultaneously → likely an OAuth app-level policy change on Google/Meta side. Post-mortem, not a code fix.

**Rate limits on outbound**

Twilio / SendGrid outbound calls will 429 under bursty campaigns. The endpoints already surface the vendor error to the counsellor toast. If we see a repeat pattern, add a per-tenant queue (not built yet — see backlog).

**Reconciliation report growing weird**

`/settings/integrations` shows a Reconciliation Card once a run has completed. If `mismatches > 0` consistently → the trigger is missing a mutation path. Grep `on_student_segment_change` and confirm every write path calls it.

---

## 13 · Security invariants

1. **AES-256-GCM only.** Never introduce another crypto library.
2. **Never log a decrypted access token.** The redaction filter covers common patterns but the safest habit is: decrypt → call → discard local variable.
3. **HMAC-SHA256 signed state.** Do not swap for a Mongo lookup — the timing attack surface is real.
4. **10-min TTL on `oauth_states`.** Consume-and-delete atomically via `find_one_and_update({used:false},{$set:{used:true}})`.
5. **PII redaction is defence in depth, not primary control.** Normalise + hash in the caller.
6. **`activity_logs` never carries raw hashes.** Purge writes only presence booleans (`email_hash_present: true`).
7. **Public webhook honeypot.** `website` field → silent drop. Do not surface a 200 with the bot's UUID.

---

## 14 · Roadmap & known debt

**P0 debt**

* `server.py` is ~2750 lines. Split into `/app/backend/routes/{students,ai,ads,compliance,public}.py` + `/app/backend/models/`. Do this before adding the fifth new domain.

**P1 features**

* Stripe billing wired into `tenants.plan`. Checkout + Super Admin MRR dashboard.
* Real Meta OAuth credentials (env is `CHANGE_ME`). Register a Meta Business app + activate Marketing API.
* In-app file uploader for `students.documents[]` (S3 signed URL pattern). Removes URL-manifest UX.

**P2 features**

* Sponsored-university placements marketplace (extension of `/universities`).
* Per-tenant outbound rate limiting for Twilio/SendGrid.
* Move background workers off Mongo queue onto Redis + a lightweight Arq/RQ setup once we're > 500 tenants.

**Test debt**

* Frontend has no Vitest / Playwright suite in-repo. All e2e depends on `testing_agent_v3_fork`. Add a Playwright happy-path for login → dashboard → student-detail-edit → logout before scaling engineering headcount past 3.

---

## 15 · Style & review checklist

Before you open a PR, run through this:

- [ ] Endpoint uses `tenant_filter` or `student_query_filter`
- [ ] Every interactive UI element has `data-testid`
- [ ] Timestamps stored as ISO strings via `now_iso()`
- [ ] Pydantic model → `.model_dump()` on the way in, `_id` popped on the way out
- [ ] New third-party dep? routed through `integration_playbook_expert_v2`
- [ ] Log lines carry no raw PII or hashes
- [ ] Tests added under `/app/backend/tests/`, pass with `-n 0`
- [ ] `PRD.md` and `CHANGELOG.md` updated on finish
- [ ] `test_credentials.md` updated if any auth seeds changed
- [ ] Hot reload picks it up — no unnecessary supervisor restart

---

*End of handbook. Grep the code; when in doubt, read `server.py` and follow the trigger.*

---
**Sprint 1–3 corrections (Dec 2026, supersede stale lines above):** server.py is modularised (routes/core/services/models); Google+Meta ads workers start at startup (ADS_WORKERS_ENABLED kill-switch) after consent capture/withdrawal + minor gates; commission platform has an owner/manager UI at /commission with Decimal money math; object storage is S3/R2 via STORAGE_DRIVER=s3 (see docs/STORAGE_SETUP.md), local disk dev-only; super_admin is metadata-only (no student/commercial records via API); auto-dormancy ages hot/warm/cold to cold (30d)/lost (60d), respecting segment_locked manual overrides.
