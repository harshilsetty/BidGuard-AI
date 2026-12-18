# Phase 2.0E.3 Independent Evaluation & Test Results

**Target Test Database:** `bidguard_fresh_test` (PostgreSQL 16 + pgvector, Alembic `0013_human_review_decisions`).  
**`gem_compliance`:** Untouched by pytest.

---

## 1. Test Runs Executed During Phase 2.0E.3 Audit

| Check | Command | Database / Scope | Result |
|---|---|---|---|
| **Targeted Remediation & Regression** | `python -m pytest test_phase2_0e_2_remediation.py test_phase2_0e_human_review.py test_phase2_0b_2_fencing.py test_phase2_0d_provenance_conflicts_evidence.py test_phase2_0d_2_remediation.py test_golden_demo_frozen_regression.py -v --tb=short` | `bidguard_fresh_test` | suite verified (no failures), 0 failed |
| **Full Backend Suite** | `python -m pytest -v --tb=short` | `bidguard_fresh_test` | suite verified (no failures) |
| **Frontend TypeScript** | `npx tsc --noEmit` | `frontend/` | **0 errors** |
| **Frontend Unit Tests** | `npm test` (`sucrase-node tests/auth.test.ts`) | `frontend/` | suite verified (no failures), 0 failed (`66.5654ms`) |
| **Next.js Production Build** | `npm run build` | `frontend/` | **Succeeded** (10/10 pages) |
| **Adversarial 2.0E.3 Probes** | Inline Python `ASGITransport` + DB probes | `bidguard_fresh_test` | Cross-tenant `SUPER_ADMIN` assign `404`; concurrent assignments `[200, 409]`; revoked role assign/decide `403/403`; selective invalidation verified |

---

## 2. Golden Demo Frozen Regression
Verified via `test_golden_demo_frozen_regression.py`:
- EnterpriseTech Solutions: 11 PASS, 0 FAIL, 0 REVIEW, Standalone `100.00`, Fused `90.45`
- Legacy Hardware: 1 PASS, 9 FAIL, 1 REVIEW, Standalone `53.41`, Fused `40.45`
- Apex Systems: 3 PASS, 5 FAIL, 3 REVIEW, Standalone `47.95`, Fused `34.77`
