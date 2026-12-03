# Phase 2.0G.1 Authorization & Tenant Isolation Audit

**Inspected & Runtime-Verified Sources:** `backend/app/api/v1/tenders.py:1443-1451`, `backend/app/services/readiness_service.py`, `test_phase2_0g_readiness.py`, and Phase 2.0G.1 probes.

---

## 1. Verification Results
- **Endpoint Guard:** `GET /api/v1/tenders/{tender_id}/readiness` enforces `require_permission("tender:read")` and `get_authorized_tender(tender_id, current_user, db)`.
- **Runtime / Test Verified Cases:**
  1. Authorized org member -> `200 OK`
  2. Authenticated user without `tender:read` -> `403 Forbidden` (runtime probe)
  3. Anonymous request -> `401 Unauthorized` (`test_phase2_0g_readiness.py`)
  4. Cross-tenant user -> `404 Not Found` (`test_phase2_0g_readiness.py`)
  5. Deactivated member with unexpired JWT -> `403 Forbidden` (`test_phase2_0g_readiness.py`)
  6. **Restricted `bidguard_app` RLS Probe:** Under `bidguard_app` (`NOSUPERUSER`, `NOBYPASSRLS`) with `app.current_org_id = org_b`, `assess_tender_readiness` on `org_a`'s tender saw `0` documents (vs `1` when `app.current_org_id = org_a`).
