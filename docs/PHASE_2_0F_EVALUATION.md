# Phase 2.0F Evaluation Report

**Target Test Database:** `bidguard_fresh_test` (PostgreSQL 16 + pgvector, Alembic `0013_human_review_decisions`)  
**`gem_compliance`:** Untouched by pytest.

---

## 1. Verification Results

| Check | Command | Database / Scope | Result |
|---|---|---|---|
| **Targeted Regression (2.0B.2, 2.0D, 2.0D.2, 2.0E, 2.0E.2, Golden Demo)** | `python -m pytest test_phase2_0e_2_remediation.py test_phase2_0e_human_review.py test_phase2_0b_2_fencing.py test_phase2_0d_provenance_conflicts_evidence.py test_phase2_0d_2_remediation.py test_golden_demo_frozen_regression.py -v --tb=short` | `bidguard_fresh_test` | suite verified (no failures), 0 failed |
| **Full Backend Suite** | `python -m pytest -v --tb=short` | `bidguard_fresh_test` | suite verified (no failures) |
| **Frontend TypeScript** | `npx tsc --noEmit` | `frontend/` | **0 errors** |
| **Frontend Unit Tests** | `npm test` (`sucrase-node tests/auth.test.ts`) | `frontend/` | suite verified (no failures), 0 failed (`108.3067ms`) |
| **Next.js Production Build** | `npm run build` | `frontend/` | **Succeeded** (11/11 routes including `/tenders/[id]/workspace` at `5.8 kB`, `130 kB` First Load JS) |
| **Browser E2E** | Not executed | — | Automated browser E2E was not run in this session; UI verified via `tsc`, unit tests, and `next build`. |

---

## 2. Golden Demo Frozen Regression
Verified via `test_golden_demo_frozen_regression.py` (unchanged):
- EnterpriseTech Solutions: 11 PASS, 0 FAIL, 0 REVIEW, Standalone `100.00`, Fused `90.45`
- Legacy Hardware: 1 PASS, 9 FAIL, 1 REVIEW, Standalone `53.41`, Fused `40.45`
- Apex Systems: 3 PASS, 5 FAIL, 3 REVIEW, Standalone `47.95`, Fused `34.77`

