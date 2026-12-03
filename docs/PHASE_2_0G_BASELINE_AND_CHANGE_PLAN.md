# Phase 2.0G Baseline and Change Plan

**Baseline Branch / HEAD:** `main` @ `1504bc8b622781a9d1c51750f7da42ef327b0c14`  
**Database Revisions:** `gem_compliance` and `bidguard_fresh_test` at `0013_human_review_decisions` (no schema migration required; all readiness metrics derive from existing authoritative tables).

---

## Change Plan
1. **Backend Service (`backend/app/services/readiness_service.py`):** Implement `TenderReadinessService.assess_tender_readiness(db, tender_id)` using bounded SQL aggregation queries (no page text loading, no N+1 queries, zero LLM calls, read-only).
2. **Backend Schemas & Route (`backend/app/schemas/tender.py`, `backend/app/api/v1/tenders.py`):** Add Pydantic response models and `GET /api/v1/tenders/{tender_id}/readiness` protected by `require_permission("tender:read")` and `get_authorized_tender`.
3. **Frontend Integration (`frontend/src/lib/types.ts`, `frontend/src/lib/api-client.ts`, `frontend/src/components/TenderLensWorkspace.tsx`):** Add typed `fetchTenderReadiness` and integrate the **Tender Intelligence Readiness** section (4 separate dimension cards, overall operational status without a composite score, important dates with provenance, and actionable data-backed checklist) into the Overview tab and a dedicated `Readiness` tab.
4. **Tests:** Add `backend/test_phase2_0g_readiness.py` and extend `frontend/tests/auth.test.ts`.
