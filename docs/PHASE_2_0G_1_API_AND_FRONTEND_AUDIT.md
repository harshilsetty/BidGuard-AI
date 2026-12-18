# Phase 2.0G.1 API Contract & Frontend Workspace Audit

**Inspected Sources:** `backend/app/schemas/tender.py:377-418`, `app.openapi()`, `frontend/src/components/TenderLensWorkspace.tsx`, `frontend/src/lib/api-client.ts`, `frontend/src/lib/types.ts`.

---

## 1. API Contract (Runtime & OpenAPI Verified)
- `GET /api/v1/tenders/{tender_id}/readiness` is registered in OpenAPI with `200` (`TenderReadinessResponse`) and `422` responses.
- Nullable `completion_pct: Optional[float] = None` is preserved; zero-denominator dimensions return `null` (rendered as `N/A` in `TenderLensWorkspace.tsx:419`).

---

## 2. Frontend Workspace Findings

### Finding P2-1: `fetchTenderReadiness` Failure Shows Infinite Loading State on Readiness Tab
- **File & Lines:** `frontend/src/components/TenderLensWorkspace.tsx:145, 368-370`
- **Actual Behavior:** Line 145 calls `fetchTenderReadiness(tenderId).catch(() => null)`, swallowing API errors (`403`, `500`, network failure). On the `readiness` tab (`line 368`), `{!readiness ? <LoadingState ... /> : ...}` renders an indefinite loading spinner whenever `readiness` is `null`.
- **Expected Behavior:** Capture a dedicated `readinessError` state on failure and render `<ErrorState message={readinessError} onRetry={loadOverview} />` so loading and error states are distinct.
- **Impact:** Bounded UI/UX defect; does not expose unauthorized data or fabricate healthy readiness counts.
- **Recommended Remediation:** Replace `.catch(() => null)` with explicit error capture and render `<ErrorState>` in the `readiness` tab when `readinessError` is set.

### Finding P3-1: Browser E2E Interaction Testing Not Executed
- **Verification Method:** Static code inspection + `npx tsc --noEmit` (0 errors), `npm test` (all checks verified), `next build` (succeeded). Live browser E2E was **NOT VERIFIED** in this environment.
