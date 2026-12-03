# Phase 2.0E.3 Route Contract Audit (P1-1)

**Inspected Sources:** `backend/app/api/router.py`, `backend/app/api/v1/tenders.py`, `backend/app/api/v1/verification_intelligence.py`, `frontend/src/lib/api-client.ts`, `backend/test_phase2_0e_2_remediation.py`, `backend/test_phase2_0e_human_review.py`, `app.openapi()`.

---

## 1. OpenAPI & Runtime Verification
- **`/api/v1/tenders/{tender_id}/review-queue`** (`GET`):
  - OpenAPI summary: `Retrieve officer human review queue` (`verification_intelligence.py`, permission `evaluation:read`, schema `OfficerReviewQueueResponse`).
  - Live HTTP call (`test_phase2_0e_human_review.py` & `test_phase2_0e_2_remediation.py`): returns `200 OK` with `total_queued` key (`OfficerReviewQueueResponse`).
- **`/api/v1/tenders/{tender_id}/tenderlens-review-queue`** (`GET`):
  - OpenAPI summary: `List Tender Review Queue` (`tenders.py`, permission `audit:read`, schema `ReviewQueueListResponse`).
  - Live HTTP call: returns `200 OK` with `items` and `total` keys (`ReviewQueueListResponse`), and rejects cross-tenant (`404`) and `BIDDER` (`403`).
- **Frontend Alignment:** `fetchTenderReviewQueue` (`api-client.ts:635`) calls `/api/v1/tenders/${tenderId}/review-queue`; `fetchTenderLensReviewQueue` (`api-client.ts:1041`) calls `/api/v1/tenders/${tenderId}/tenderlens-review-queue`.

**Result:** **P1-1 FIXED.** No duplicate or shadowed routes remain.
