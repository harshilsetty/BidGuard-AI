# Phase 2.0G.1 Independent Audit Baseline

**Audit Phase:** 2.0G.1 — Independent Acceptance Audit (Strictly Read-Only)  
**Repository:** `harshilsetty/BidGuard-AI`  
**Branch / HEAD:** `main` @ `1504bc8b622781a9d1c51750f7da42ef327b0c14`

---

## 1. Environment & Database State
- **`gem_compliance`:** Alembic `0013_human_review_decisions`, `bidguard_app` (`rolsuper=False`, `rolbypassrls=False`, `rolcanlogin=True`). Not used for pytest.
- **`bidguard_fresh_test`:** Alembic `0013_human_review_decisions`, `bidguard_app` (`rolsuper=False`, `rolbypassrls=False`, `rolcanlogin=True`). Used for all pytest and isolated probes.
- **Phase 2.0G Files Verified:**
  - `backend/app/services/readiness_service.py`
  - `backend/app/schemas/tender.py` (`TenderReadinessResponse`, `ReadinessDimensionResponse`, `ReadinessImportantDateResponse`, `ReadinessChecklistItemResponse`)
  - `backend/app/api/v1/tenders.py` (`GET /{tender_id}/readiness`)
  - `backend/test_phase2_0g_readiness.py`
  - `frontend/src/lib/types.ts`, `frontend/src/lib/api-client.ts` (`fetchTenderReadiness`), `frontend/src/components/TenderLensWorkspace.tsx`, `frontend/tests/auth.test.ts`.
