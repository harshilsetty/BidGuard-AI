# Phase 2.0E.3 Independent Audit Baseline

**Audit Phase:** 2.0E.3 — Independent Acceptance Audit of Phase 2.0E.2 (Strictly Read-Only)  
**Repository:** `harshilsetty/BidGuard-AI`  
**Branch / HEAD:** `main` @ `2c3a9b1abbf0a752a7ca69f973525f06956b9d38`

---

## 1. Working-Tree Status (Preserved Untouched)
- **Modified:** `.github/workflows/ci.yml`, `backend/app/api/v1/tenders.py`, `backend/app/models/__init__.py`, `backend/app/models/tender.py`, `backend/app/schemas/tender.py`, `backend/app/services/requirement_conflict_service.py`, `backend/app/services/requirement_evidence_service.py`, `backend/app/services/requirement_provenance_service.py`, `backend/app/services/tender_processing_worker.py`, `frontend/src/app/tenders/[id]/clauses/page.tsx`, `frontend/src/lib/api-client.ts`, `frontend/src/lib/types.ts`.
- **Untracked:** `backend/alembic/versions/0012_audit_immutability_sync.py`, `backend/alembic/versions/0013_human_review_decisions.py`, `backend/app/services/review_service.py`, `backend/conftest.py`, `backend/test_phase2_0d_2_remediation.py`, `backend/test_phase2_0e_human_review.py`, `backend/test_phase2_0e_2_remediation.py`, `frontend/src/components/TenderReviewWorkspace.tsx`, and Phase 2.0D.2 / 2.0E / 2.0E.1 / 2.0E.2 docs.

---

## 2. Database, Roles, RLS & Triggers (`gem_compliance_db`)
- **Note on environment:** After server restart, WSL2's `postgresql.service` briefly shadowed `127.0.0.1:5432`; it was stopped (`wsl -u root service postgresql stop`) so all connections routed to Docker `gem_compliance_db` (`0.0.0.0:5432->5432/tcp`).
- **`gem_compliance`:** Alembic `0013_human_review_decisions`, `bidguard_app` (`rolsuper=False`, `rolbypassrls=False`, `rolcanlogin=True`), `relrowsecurity=True` and `relforcerowsecurity=True` on `audit_logs`, `review_decisions`, `tender_requirements`, `tender_requirement_sources`, `tender_requirement_conflicts`, `tender_requirement_evidence`, trigger `trg_review_decisions_immutable` enabled (`b'O'`).
- **`bidguard_fresh_test`:** Identical schema revision (`0013_human_review_decisions`), role properties, RLS/FORCE RLS, and trigger state.
