# Phase 2.0E.3 Reviewer Assignment Authorization Audit (P2-1)

**Inspected & Probed Sources:** `backend/app/services/review_service.py` (`assign_reviewer`), `backend/app/api/v1/tenders.py`, `backend/app/api/deps.py`, `test_phase2_0e_2_remediation.py`, and Phase 2.0E.3 adversarial probes.

---

## 1. Verification Results
- **Caller Authorization:** `POST /api/v1/tenders/{tender_id}/review-assignments` requires `user:manage` (`PROCUREMENT_OFFICER`, `AUDITOR`, `BIDDER` -> `403`; cross-tenant -> `404`).
- **Assignee Live Permission Check (`review_service.py:210-243`):**
  - Queries `User` with `User.organization_id == tender.organization_id` and `User.is_active == True`, eager-loading `UserRole -> Role -> RolePermission -> Permission`.
  - Rejects `BIDDER` and `AUDITOR` assignees with `403 Forbidden` (`test_phase2_0e_2_remediation.py`).
  - **Revoked Role/Permission Probe:** Deleting `UserRole` for a `PROCUREMENT_OFFICER` in DB immediately caused `assign_reviewer` to return `403` and the officer's unexpired JWT to return `403` on `POST /review-decisions`.
  - **Cross-Tenant `SUPER_ADMIN` Probe:** Assigning a `SUPER_ADMIN` belonging to another organization returned `404` (`User.organization_id == tender.organization_id` enforced).
  - **Concurrency:** Simultaneous `asyncio.gather` on `review-assignments` returned `[200, 409]`.

**Result:** **P2-1 FIXED.**
