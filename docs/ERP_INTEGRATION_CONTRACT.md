# AgriFlow ERP — Shared System & Integration Contract

**Version:** 1.0 (Approved Baseline)  
**Source of Truth:** `agriflow-backend` (`/api/v1`, OpenAPI `/openapi.json`)  
**Repositories Covered:**
- **Backend:** `agriflow-backend` (`main` @ `68875bc`)
- **Admin & Manager Web:** `agriflow-admin-web` (`main` @ `2e5f5cf`)
- **Farmer Web:** `farmer_web` (`main` @ `3bf78ee`)

---

## 1. Approved Role Model (`UserRole`)

Exactly three database roles exist (`app/models/enums.py`):
- `super_admin`: Canonical technical representation of **Admin**. Holds global system administration, manager management, seed catalog/inventory management, market-rate administration, bank-change request review & sensitive reveal, warehouse creation/deletion, **final grain-sale approval**, **final payout authorization**, reports, and audit logs.
- `manager`: Regional/operational staff (scoped by `staff_profiles.assigned_region` when set). Handles farmer onboarding/approval, farm visits & crop inspections, booking slot management, grain weighing/moisture/grading/inspection & procurement preparation, warehouse inventory operations, and seed-purchase review. **Must NOT bypass final `super_admin` approval or final payout authorization.**
- `farmer`: Self-service portal user. Strictly scoped to own identity (`current_user.id` derived from authenticated token/session; never trusted from client `farmer_id`).

### Permission Matrix

| Module / Operation | `super_admin` (Admin) | `manager` | `farmer` | Notes |
| :--- | :---: | :---: | :---: | :--- |
| Manager CRUD, status, password reset (`manager.manage`) | ✅ | ❌ | ❌ | `super_admin` only |
| Audit logs (`audit.read`) | ✅ | ❌ | ❌ | `super_admin` only |
| Seed catalog CRUD & warehouse assignment (`seed.manage`) | ✅ | ❌ | ❌ | `super_admin` only |
| Seed catalog read (`seed.read`) | ✅ | ✅ | ✅ | Public summary at `/public/seeds` |
| Seed purchase create (`seed.purchase`) | ✅ | ❌ | ✅ | Moves `stock_kg` → `on_hold_kg`; idempotent |
| Seed purchase status review (`seed_purchase.review`) | ✅ | ✅ | ❌ | Confirms `PAID` or `FAILED` (restocks) |
| Market rates create / bulk (`market_rate.manage`) | ✅ | ❌ | ❌ | `super_admin` only; atomic bulk |
| Market rates read (`market_rate.read`) | ✅ | ✅ | ✅ | Public at `/public/market-rates` |
| Farmer list / detail / create / approve | ✅ | ✅ (region-scoped) | ❌ | Public `/auth/register` → `PENDING` |
| Farmer own profile & KYC upload | ❌ | ❌ | ✅ (own) | Derived from authenticated `user.id` |
| Bank-change request submit (`bank_change.request`) | ❌ | ❌ | ✅ (own) | Stores encrypted account number |
| Bank-change review & reveal (`bank_change.review`) | ✅ | ❌ | ❌ | `GET /farmers/{id}/bank-details` audited |
| Crop cycles (`crop.create`, `crop.read`) | ✅ | ✅ (read, region) | ✅ (own) | Independent of seed purchase approval |
| Farm visits & inspections (`visit.*`) | ✅ | ✅ (region-scoped) | ✅ (own read) | Months 1–6 schedule (see §4) |
| Delivery slots & bookings (`booking.*`) | ✅ | ✅ (review) | ✅ (own create/read/cancel) | Capacity enforced via `FOR UPDATE` |
| Grain procurement: inspect / weigh / grade (`grain_sale.inspect`, `procurement.manage`) | ✅ | ✅ | ❌ | Moves `PENDING` → `RECEIVED` |
| Grain procurement: **final approval** (`grain_sale.review`) | ✅ | ❌ | ❌ | **Updated per Decision 5**: `super_admin` only |
| Grain procurement & ledger: **final payout** (`grain_sale.pay`, `transaction.pay`) | ✅ | ❌ | ❌ | **Updated per Decision 5**: `super_admin` only |
| Warehouse create / delete (`warehouse.create`) | ✅ | ❌ | ❌ | `super_admin` only |
| Warehouse inventory & slot ops (`warehouse.manage`) | ✅ | ✅ | ❌ | `SELECT ... FOR UPDATE` |

---

## 2. Authentication & Session Architecture

### Web Portals (`agriflow-admin-web`, `farmer_web`) — `HttpOnly` Cookies + CSRF
- **Login** (`POST /api/v1/auth/login` or `POST /api/v1/farmer/auth/login`):
  - Sets `HttpOnly`, `SameSite=Lax` (or `None; Secure` if cross-site prod), `Secure` (in `ENVIRONMENT=production`), `Path=/api/v1`:
    - `agriflow_access_token` (15 min)
    - `agriflow_refresh_token` (30 days, `Path=/api/v1/auth` & `/api/v1/farmer/auth` or `/api/v1`)
  - Sets JS-readable `agriflow_csrf_token` cookie (`HttpOnly=False`, same `SameSite`/`Secure`) for double-submit CSRF protection.
  - Web clients MUST send `credentials: 'include'` (`withCredentials: true`) and attach `X-CSRF-Token: <cookie value>` on state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`).
  - Web clients MUST NOT store `access_token` or `refresh_token` in `localStorage` or `sessionStorage`.
- **Refresh** (`POST /api/v1/auth/refresh`, `POST /api/v1/farmer/auth/refresh`):
  - Reads `refresh_token` from `agriflow_refresh_token` cookie (or JSON body for mobile/Bearer clients).
  - Rotates opaque refresh token (SHA-256 hash stored in `refresh_tokens`); reuse of a revoked token revokes all sessions for that user.
- **Logout** (`POST /api/v1/auth/logout`, `POST /api/v1/farmer/auth/logout`):
  - Revokes all user refresh tokens server-side and clears all auth/CSRF cookies.
- **Mobile / API Clients (`farmer_flutter`)**:
  - `Authorization: Bearer <access_token>` and JSON `{ refresh_token }` remain supported when cookies are absent.

---

## 3. Sensitive Data & KYC Storage Contract

- `SENSITIVE_ENCRYPTION_KEY` MUST be configured independently of `JWT_SECRET_KEY`. Production startup (`Settings.validate_for_production()`) MUST fail if `SENSITIVE_ENCRYPTION_KEY` is missing or placeholder.
- Aadhaar, bank account numbers, IFSC, and UPI IDs are masked in all default list/detail responses (`XXXX-XXXX-1234`, `XXXX-1234`).
- Full bank details are revealed ONLY via `GET /api/v1/farmers/{farmer_id}/bank-details` (`bank_change.review` permission), recorded in `audit_logs`, and never cached in browser storage or console logs.
- Private KYC buckets (`farmer-documents`, `farm-visits`, `crop-scans`) MUST return short-lived signed URLs (both S3 presigned GET and Supabase Storage signed URLs) — never `/object/public/` URLs for private buckets.

---

## 4. Proposed Field Inspection Schedule (For Confirmation — Decision 4)

Current DB constraint (`ck_farm_visits_visit_month`) enforces `visit_month IN (1, 2, 3, 4, 5, 6)`.
- **Proposed Standard Schedule** (not yet auto-enforced; existing rules preserved until confirmed):
  - **Month 1:** Initial sowing & germination verification
  - **Month 2:** Vegetative growth & pest/weed check
  - **Month 3:** Flowering / pre-boll / mid-cycle health check
  - **Month 4:** Grain filling / pod development & moisture/yield pre-estimate
  - **Month 5:** Pre-harvest maturity & quality readiness
  - **Month 6:** Harvest completion & post-harvest residue/yield reconciliation

---

## 5. Cross-Repository Endpoint Compatibility Matrix (Key Gaps to Fix)

| Feature | Backend Endpoint | Admin Web Status | Farmer Web Status | Action Required |
| :--- | :--- | :--- | :--- | :--- |
| Login / Refresh / Logout | `POST /auth/login`, `/auth/refresh`, `/auth/logout` & `/farmer/auth/*` | Uses `localStorage`/`sessionStorage` + Bearer | Sends `{}` refresh without cookie support on backend; silent `/auth/*` fallback | Implement cookie auth + CSRF on backend; migrate both frontends; remove silent fallback |
| Bank-change reveal | `GET /farmers/{id}/bank-details` | Not wired in `BankRequestsView.tsx` | N/A | Wire reveal button + modal for `super_admin` only |
| Grain sale final approval & pay | `PATCH /grain-sales/{id}/review`, `/pay` | Allowed for `manager` in UI & backend | Read-only | Restrict `grain_sale.review`, `grain_sale.pay`, `transaction.pay` to `super_admin` in backend & Admin UI |
| Payout confirmation metadata | `PATCH /grain-sales/{id}/pay`, `/transactions/{id}/pay` | Needs reference/evidence fields | Displays status/reference | Ensure backend records `payment_reference`, `confirmed_by`, `confirmed_at`, `evidence_url`/`notes` |
| Error handling & pagination | All list/detail endpoints | Silent `.catch(() => [])` & fixed `page_size: 100` | Mostly clean; verify all services | Remove silent `.catch(() => [])` fallbacks; use real pagination & error states |
| Hardcoded creds / E2E safety | N/A | `src/index/index.js` has default creds string | Weak `PLAYWRIGHT_BASE_URL` prod check | Remove default creds string; harden E2E production-host guard |

---

## 6. Phased Implementation Plan

1. **Phase 3 — Backend (`agriflow-backend`)**:
   - Enforce `SENSITIVE_ENCRYPTION_KEY` in production & remove `JWT_SECRET_KEY` fallback in prod.
   - Implement `HttpOnly` cookie + CSRF support alongside Bearer token compatibility in `auth.py`, `farmer/auth.py`, `dependencies.py`, and `config.py`/`main.py`.
   - Enforce Decision 5 RBAC: restrict `grain_sale.review` (final approval), `grain_sale.pay`, and `transaction.pay` to `super_admin`; verify `manager` can still inspect (`grain_sale.inspect`, `procurement.manage`) and prepare settlements (`PENDING` → `RECEIVED`).
   - Fix Supabase private-bucket signed URL generation in `app/integrations/storage.py`.
   - Verify manual payout confirmation fields (`payment_reference`, confirmer, timestamp) and `Decimal` / idempotency / concurrency invariants.
   - Run full `pytest` suite against local `postgresql-x64-19` + `fakeredis` and `ruff check`.
2. **Phase 4 — Admin & Manager Web (`agriflow-admin-web`)**:
   - Remove `localStorage`/`sessionStorage` token storage; migrate `client.ts` & `authService.js` to `credentials: 'include'` + `X-CSRF-Token` + cookie refresh.
   - Remove `admin` role aliases where appropriate, enforce `super_admin`-only final grain approval & payout UI controls.
   - Wire `GET /farmers/{id}/bank-details` reveal flow in `BankRequestsView.tsx`.
   - Remove `.catch(() => [])` silent fallbacks and hardcoded default creds in `src/index/index.js`.
   - Run `vitest`, `next lint`, and `next build`.
3. **Phase 5 — Farmer Web (`farmer_web`)**:
   - Remove `localStorage` token helpers in `apiClient.ts`; fix refresh interceptor (`withCredentials: true`, `X-CSRF-Token`); remove silent `/auth/*` fallback in `authService.ts`.
   - Harden `e2e/farmer-portal.spec.ts` production-target guard.
   - Run `vitest`, `tsc --noEmit`, `next lint`, and `next build`.
4. **Phase 6 & 7 — Cross-Repo Contract & E2E Workflow Verification**:
   - Export/validate OpenAPI schema and run cross-repo contract + E2E workflow tests against local backend + Postgres.
5. **Phase 8 — Production-Readiness Report**.
