# Phase 2.0G.1 Regression & Verification Results

**Target Test Database:** `bidguard_fresh_test` (PostgreSQL 16 + pgvector, Alembic `0013_human_review_decisions`).  
**`gem_compliance`:** Never used for pytest.

---

## 1. Executed Test Runs

| Suite | Command | Database / Scope | Result |
|---|---|---|---|
| **Targeted Readiness & Phase 2.0A–2.0G Regression** | `python -m pytest test_phase2_0g_readiness.py test_phase2_0e_2_remediation.py test_phase2_0e_human_review.py test_phase2_0b_2_fencing.py test_phase2_0d_provenance_conflicts_evidence.py test_phase2_0d_2_remediation.py test_golden_demo_frozen_regression.py -v --tb=short` | `bidguard_fresh_test` | **16 passed, 18 warnings in 20.75s** |
| **Full Backend Pytest Suite** | `python -m pytest -v --tb=short` | `bidguard_fresh_test` | **348 passed, 30 warnings in 293.23s (0:04:53)** |
| **Frontend TypeScript** | `npx tsc --noEmit` | `frontend/` | **0 errors** |
| **Frontend Unit Tests** | `npm test` (`sucrase-node tests/auth.test.ts`) | `frontend/` | **15 passed, 0 failed** (`110.7371ms`) |
| **Next.js Production Build** | `npm run build` | `frontend/` | **Succeeded** (`/tenders/[id]/workspace` at `6.82 kB`, `131 kB` First Load JS) |
| **Audit Runtime Probes** | Calculation, SQL query count (`7`), zero-side-effect (`True`), missing `tender:read` (`403`), `bidguard_app` RLS (`0` vs `1`) | `bidguard_fresh_test` | **All passed** |
| **Browser E2E** | Not executed | — | **NOT VERIFIED** |

---

## 2. Golden Demo Frozen Regression
Verified via `test_golden_demo_frozen_regression.py` (unchanged):
- EnterpriseTech Solutions: 11 PASS, 0 FAIL, 0 REVIEW, Standalone `100.00`, Fused `90.45`
- Legacy Hardware: 1 PASS, 9 FAIL, 1 REVIEW, Standalone `53.41`, Fused `40.45`
- Apex Systems: 3 PASS, 5 FAIL, 3 REVIEW, Standalone `47.95`, Fused `34.77`
